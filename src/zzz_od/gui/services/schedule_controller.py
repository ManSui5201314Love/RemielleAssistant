"""在 Qt 主线程托管定时服务，复用现有应用运行入口。"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

from PySide6.QtCore import QCoreApplication, QObject, Qt, QThread, QTimer, Signal, Slot

from one_dragon.base.config.game_account_config import GameAccountConfig
from one_dragon.base.config.schedule_config import ScheduleConfig, ScheduleTask
from one_dragon.base.operation.application.application_const import ONE_DRAGON_APP_ID
from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunContextStateEventEnum,
    ApplicationRunResult,
    RunFinishReason,
)
from one_dragon.base.operation.application.schedule_service import ScheduleService
from one_dragon.base.operation.context_event_bus import ContextEventItem
from one_dragon.utils.log_utils import log

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_selection import (
        ApplicationSelection,
    )
    from zzz_od.context.zzz_context import ZContext


T = TypeVar('T')


class ScheduleController(QObject):
    """界面操作、运行停止事件和 Future 结果统一回到 Qt 线程处理。"""

    changed = Signal()
    error = Signal(str)
    _stop_received = Signal(object)

    def __init__(self, ctx: ZContext, parent: QObject | None = None, config: ScheduleConfig | None = None) -> None:
        """启动一秒定时器；配置损坏时保留错误和原文件供界面显示。"""
        app = QCoreApplication.instance()
        if app is None or QThread.currentThread() != app.thread():
            raise RuntimeError('定时控制器必须在 Qt 主线程中创建')
        super().__init__(parent)
        self.ctx: ZContext = ctx
        self.error_message: str = ''
        self._error_serial: int = 0
        self._closed: bool = False
        self._cancel_requests: set[str | None] = set()
        self._seen_stop_generation: int = ctx.run_context.stop_generation
        self._fingerprint: tuple[Any, ...] | None = None
        self.service: ScheduleService = ScheduleService(config if config is not None else ScheduleConfig(), self._launch, self._is_busy)
        self._stop_received.connect(self._on_stop_received, Qt.ConnectionType.QueuedConnection)
        self.ctx.run_context.event_bus.listen_event(ApplicationRunContextStateEventEnum.STOP, self._on_context_stop)
        self._timer: QTimer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._tick()
        self._timer.start()

    def _report_error(self, action: str, error: Exception) -> None:
        """保留完整错误供页面展示，相同定时错误只通知一次。"""
        message = f'{action}：{error}'
        self._error_serial += 1
        if self.error_message != message:
            log.error(message, exc_info=True)
            self.error_message = message
            self.error.emit(message)

    def _invoke(self, action: str, callback: Callable[[], T], fallback: T) -> T:
        """界面边界统一处理异常，失败时不伪装成操作成功。"""
        if self._closed:
            return fallback
        serial = self._error_serial
        try:
            self._sync_stop_generation()
            result = callback()
        except Exception as error:
            self._report_error(action, error)
            result = fallback
        else:
            if self._error_serial == serial and not self.service.config.load_error:
                self.error_message = ''
        self._notify_changed()
        return result

    def _is_busy(self) -> bool:
        """初始化期间仅排队，准备完成后才尝试取得现有运行权。"""
        return (bool(self._cancel_requests) or not self.ctx.ready_for_application
                or self.ctx.run_context.stop_generation != self._seen_stop_generation
                or self.ctx.run_context.is_busy)

    def _launch(self, task: ScheduleTask) -> Future[ApplicationRunResult] | None:
        """核实目标后提交；账号切换由持有运行权的上下文负责。"""
        try:
            if not self.ctx.ready_for_application:
                raise RuntimeError('应用尚未初始化完成，请稍后运行')
            if not any(instance.idx == task.instance_idx for instance in self.ctx.one_dragon_config.instance_list):
                raise ValueError(f'定时任务的目标账号不存在：{task.instance_idx}')
            run_context = self.ctx.run_context
            if not run_context.is_app_registered(task.app_id) or (task.app_id != ONE_DRAGON_APP_ID and not run_context.is_app_standalone_available(task.app_id)):
                raise ValueError(f'目标应用不存在或不允许单独运行：{task.app_id}')
            if task.group_id not in self.ctx.app_group_manager.get_group_list(task.instance_idx):
                raise ValueError(f'目标应用组不存在：{task.group_id}')
            game_path = GameAccountConfig(task.instance_idx).game_path
            if not game_path or not Path(game_path).is_file():
                raise ValueError(f'账号 {task.instance_idx} 的游戏路径未配置或文件不存在：{game_path}')
            return run_context.submit_application(
                task.app_id, task.instance_idx, task.group_id, single_instance=True,
                expected_stop_generation=self._seen_stop_generation,
            )
        except Exception as error:
            # 纯服务会记录 failed，Qt 宿主同时向界面提供可读错误。
            self._report_error('定时任务启动失败', error)
            raise

    @Slot()
    def _tick(self) -> None:
        """Future 完成也只在此主线程入口写入配置。"""
        def tick() -> None:
            # 取消落盘失败时先重试取消，不能在磁盘恢复后意外启动旧请求。
            for task_id in tuple(self._cancel_requests):
                self._cancel_pending(task_id)
            self.service.tick()
        self._invoke('定时调度失败', tick, None)

    def _notify_changed(self) -> None:
        """状态或当前分钟改变才刷新页面，避免每秒重建列表。"""
        now = datetime.now().replace(second=0, microsecond=0)
        run_context = self.ctx.run_context
        fingerprint = (
            self.service.config, self.service.config.change_count, self.service.pending_count,
            self.service.running_task_id, self.error_message, now,
            self.ctx.ready_for_application, run_context.is_busy,
            run_context.run_status_text,
        )
        if fingerprint != self._fingerprint:
            self._fingerprint = fingerprint
            self.changed.emit()

    def upsert(self, task: ScheduleTask) -> bool:
        """创建或修改计划，同时撤销该计划以前的排队请求。"""
        def save() -> bool:
            self.service.upsert(task)
            return True
        return self._invoke('保存定时任务失败', save, False)

    def remove(self, task_id: str) -> bool:
        """删除计划并移除等待请求。"""
        def remove() -> bool:
            self.service.remove(task_id)
            return True
        return self._invoke('删除定时任务失败', remove, False)

    def set_enabled(self, task_id: str, enabled: bool) -> bool:
        """修改启用状态，不保留以前的等待请求。"""
        def update() -> bool:
            self.service.set_enabled(task_id, enabled)
            return True
        return self._invoke('更新定时任务失败', update, False)

    def submit_plan(self, selection: ApplicationSelection, generation: int) -> Future[ApplicationRunResult]:
        """沿用定时任务的主线程、游戏路径检查与停止序号。"""
        if self._closed or QThread.currentThread() != self.thread():
            raise ValueError('调度器暂不可用，请在主窗口重试')
        account = selection.account
        if self.ctx.current_instance_idx != account or not any(
                item.idx == account for item in self.ctx.one_dragon_config.instance_list):
            raise ValueError('当前账号已改变，请重新安排')
        if generation != self.ctx.run_context.stop_generation:
            raise ValueError('确认期间已停止任务，请重新安排')
        self._sync_stop_generation()
        path = GameAccountConfig(account).game_path
        if not path or not Path(path).is_file():
            raise ValueError('请先在账号设置中选择有效的游戏路径')
        return self.service.run_selection(
            lambda: self.ctx.run_context.submit_selection(selection, expected_stop_generation=generation))

    def run_now(self, task_id: str) -> bool:
        """立即运行或按计划的忙碌策略排队、跳过。"""
        return self._invoke('立即运行失败', lambda: self.service.run_now(task_id), False)

    def cancel_pending(self, task_id: str | None = None) -> int:
        """取消一个或全部尚未启动的请求。"""
        return self._invoke('取消等待任务失败', lambda: self._cancel_pending(task_id), 0)

    def _cancel_pending(self, task_id: str | None) -> int:
        """记住取消意图，落盘失败时阻止交出队列并等待下次重试。"""
        self._cancel_requests.add(task_id)
        cancelled = self.service.cancel_pending(task_id)
        self._cancel_requests.discard(task_id)
        return cancelled

    def _sync_stop_generation(self) -> None:
        """先取消停止之前的旧队列，再允许用户创建新请求；写失败时保留取消意图。"""
        generation = self.ctx.run_context.stop_generation
        if generation != self._seen_stop_generation:
            self._cancel_pending(None)
            self._seen_stop_generation = generation

    def stop_all(self) -> None:
        """先撤销等待队列，再停止当前运行，避免停止后启动下一项。"""
        def stop() -> None:
            try:
                self._cancel_pending(None)
            finally:
                self.ctx.run_context.stop_running()
        self._invoke('停止运行失败', stop, None)

    def toggle_pause(self) -> None:
        """复用运行上下文的暂停与继续机制。"""
        self._invoke('切换暂停状态失败', self.ctx.run_context.switch_context_pause_and_run, None)

    def _on_context_stop(self, event: ContextEventItem) -> None:
        """事件总线可能在后台线程回调，仅传递到 Qt 主线程。"""
        self._stop_received.emit(event.data)

    @Slot(object)
    def _on_stop_received(self, result: object) -> None:
        """STOP 仅作唤醒提示，是否取消由停止序号决定，旧事件不能取消新队列。"""
        if not self._closed and getattr(result, 'finish_reason', None) == RunFinishReason.STOPPED:
            self._invoke('同步停止状态失败', self._sync_stop_generation, None)

    def reload(self) -> bool:
        """无运行和等待请求时重读磁盘；读取失败锁住旧配置写入。"""
        def replace() -> bool:
            if self.service.running_task_id is not None or self.service.pending_count or self.ctx.run_context.is_busy:
                raise RuntimeError('请先停止运行并取消等待任务，再重新加载定时配置')
            loaded = ScheduleConfig(self.service.config.file_path)
            if loaded.load_error:
                # 旧列表继续供用户查看，但不能用旧内存覆盖磁盘坏文件。
                self.service.config.load_error = loaded.load_error
                raise ValueError(loaded.load_error)
            new_service = ScheduleService(loaded, self._launch, self._is_busy)
            # 先验证并落盘重启恢复状态，成功后才替换旧服务。
            new_service.tick()
            self.service.shutdown()
            self.service = new_service
            return True
        return self._invoke('重新加载定时配置失败', replace, False)

    def overview_summary(self) -> dict[str, Any]:
        """按当前账号显示下次计划，计划管理页依旧展示全部账号。"""
        now = datetime.now()
        account = getattr(self.ctx, 'current_instance_idx', None)
        next_at: datetime | None = None
        next_name = ''
        enabled_count = 0
        for task in self.service.tasks:
            if account is not None and task.instance_idx != account:
                continue
            enabled_count += int(task.enabled)
            at = self.service.next_run(task, now)
            if at is not None and (next_at is None or at < next_at):
                next_at, next_name = at, task.name
        pending = self.service.pending_for(account) if account is not None else self.service.pending_count
        return {'next_run': next_at, 'next_name': next_name, 'enabled_count': enabled_count, 'pending_count': pending}

    def shutdown(self) -> None:
        """关闭定时器和事件监听，撤销队列并停止当前运行。"""
        if self._closed:
            return
        self._timer.stop()
        self.ctx.run_context.event_bus.unlisten_event(ApplicationRunContextStateEventEnum.STOP, self._on_context_stop)
        try:
            self.service.shutdown()
        except Exception as error:
            self._report_error('关闭定时服务失败', error)
        finally:
            try:
                if self.service.running_task_id is not None or self.ctx.run_context.is_busy:
                    self.ctx.run_context.stop_running()
            except Exception as error:
                self._report_error('关闭时停止运行失败', error)
            self._closed = True
            self._notify_changed()
