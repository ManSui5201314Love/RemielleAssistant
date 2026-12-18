from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict
from enum import StrEnum
from threading import Event, Lock, RLock, get_ident
from typing import TYPE_CHECKING, TypeVar

from one_dragon.base.operation.application.application_const import (
    DEFAULT_GROUP_ID,
    ONE_DRAGON_APP_ID,
)
from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult as ApplicationRunResult,
)
from one_dragon.base.operation.application.application_run_state import (
    ExecutionSession,
    RunMonitorFrame,
    RunPhase,
    TaskOutcome,
)
from one_dragon.base.operation.application.application_run_state import (
    RunFinishReason as RunFinishReason,
)
from one_dragon.base.operation.application.application_selection import (
    ApplicationSelection,
    active_selection,
    group_for_run,
    selected_config,
    selection_scope,
)
from one_dragon.base.operation.context_event_bus import ContextEventBus
from one_dragon.base.operation.notify_pool import NotifyPool
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.utils import thread_utils
from one_dragon.utils.i18_utils import gt
from one_dragon.utils.log_utils import log

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_config import (
        ApplicationConfig,
    )
    from one_dragon.base.operation.application.application_factory import (
        ApplicationFactory,
    )
    from one_dragon.base.operation.application_base import Application
    from one_dragon.base.operation.application_run_record import AppRunRecord
    from one_dragon.base.operation.one_dragon_context import OneDragonContext
    from one_dragon.base.operation.operation import Operation


class ApplicationRunContextStateEnum(StrEnum):
    """应用运行上下文状态枚举。"""

    STOP = "STOP"  # 停止状态
    RUNNING = "RUNNING"  # 正在运行状态
    PAUSE = "PAUSE"  # 暂停状态


class ApplicationRunContextStateEventEnum(StrEnum):
    """应用运行上下文状态事件枚举。"""

    START = "start"  # 开始运行事件
    PAUSE = "pause"  # 暂停运行事件
    RESUME = "resume"  # 恢复运行事件
    STOP = "stop"  # 停止运行事件
    FINISHED = "finished"  # 应用执行真正结束事件（线程收尾完成，可以安全替换模块）


CONFIG = TypeVar('CONFIG', bound="ApplicationConfig")
RECORD = TypeVar('RECORD', bound="AppRunRecord")

class ApplicationRunContext:
    """应用运行上下文管理类。

    负责管理应用的生命周期、状态转换、实例创建和运行调度。
    提供应用注册、状态查询、异步运行等功能，并维护当前运行的应用信息。

    Attributes:
        _application_factory_map: 应用工厂映射表，存储app_id到工厂的对应关系
        default_group_apps: 默认进入蕾米埃尔小助手列表的应用ID列表
        standalone_apps: 允许用户在通用应用列表中选择的应用ID列表
        _run_state: 当前运行状态
        _executor: 线程池执行器，用于异步运行应用
        current_app_id: 当前运行的应用ID
        current_instance_idx: 当前运行的实例下标
        current_group_id: 当前运行的组ID
    """

    def __init__(
        self,
        ctx: OneDragonContext
    ):
        """
        初始化应用运行上下文。

        创建空的工厂映射表、设置初始状态为停止、初始化线程池和事件总线。
        """
        self.ctx: OneDragonContext = ctx
        self._application_factory_map: dict[str, ApplicationFactory] = {}
        self._run_state: ApplicationRunContextStateEnum = (
            ApplicationRunContextStateEnum.STOP
        )
        self._executor = ThreadPoolExecutor(
            thread_name_prefix="one_dragon_app_run_context", max_workers=1
        )
        self.event_bus: ContextEventBus = ContextEventBus()
        self.default_group_apps: list[str] = []  # 默认进入蕾米埃尔小助手列表的应用ID列表
        self.standalone_apps: list[str] = []  # 允许在通用应用列表中选择的应用ID列表

        # 当前运行的应用
        self.current_app_id: str | None = None
        self.current_instance_idx: int | None = None
        self.current_group_id: str | None = None
        self.current_application: Application | Operation | None = None
        self.last_run_result: ApplicationRunResult | None = None
        # 同步运行应用的最近一次结果，供 backend 运行槽固化终态使用。
        self.last_application_result: OperationResult | None = None
        # 运行权覆盖初始化、执行和收尾；STOP 只是停止请求，不能提前释放。
        self._execution_lock: Lock = Lock()
        self._state_lock: RLock = RLock()
        self._cancel_requested: Event = Event()
        self._shutting_down: bool = False
        self._execution: ExecutionSession | None = None
        self._starting_thread_id: int | None = None
        self._stop_generation: int = 0
        self.task_results: list[dict[str, object]] = []
        self._report_id: str | None = None
        # 通知池，应用开始时清空重用。
        self.notify_pool: NotifyPool = NotifyPool()

    @property
    def is_stop_requested(self) -> bool:
        return self._cancel_requested.is_set()

    def get_application_issues(self, app_id: str, instance_idx: int, group_id: str) -> list[ApplicationIssue]:
        """业务上下文可覆盖准入规则；通用框架与旧插件默认不增加限制。"""
        checker = getattr(type(self.ctx), 'get_application_issues', None)
        return checker(self.ctx, app_id, instance_idx, group_id) if callable(checker) else []

    def get_group_issues(self, instance_idx: int, group_id: str) -> list[ApplicationIssue]:
        """只读检查所有启用任务，不用旧完成状态过滤，也不重置记录。"""
        config = group_for_run(self.ctx, instance_idx, group_id)
        if config is None:
            raise ValueError(f'未找到应用组 {group_id}')
        issues: list[ApplicationIssue] = []
        for item in config.app_list:
            if not item.enabled:
                continue
            if not self.is_app_registered(item.app_id):
                issues.append(ApplicationIssue('unregistered_application', f'任务未注册：{item.app_id}', item.app_id))
                continue
            try:
                issues.extend(self.get_application_issues(item.app_id, instance_idx, group_id))
            except Exception as exc:
                log.exception('运行前读取任务 %s 的配置失败', item.app_id)
                issues.append(ApplicationIssue('config_error', f'配置读取失败：{exc}', item.app_id))
        return issues

    def recover_for_next_application(self, app_id: str) -> OperationResult:
        """只在业务上下文明确支持恢复时调用，不重放失败任务。"""
        if self._cancel_requested.is_set():
            return OperationResult(False, '人工结束')
        recover = getattr(type(self.ctx), 'recover_for_next_application', None)
        return recover(self.ctx, app_id) if callable(recover) else OperationResult(True)

    def record_task_result(self, app_id: str, state: str, status: str = '', group_id: str | None = None) -> None:
        """逐项结果与最终完成原因分开记录，账号和组共同确定条目。"""
        idx = self.ctx.current_instance_idx
        group = group_id or self.current_group_id or ''
        with self._state_lock:
            entry = next((item for item in self.task_results if (item['app_id'], item['instance_idx'], item['group_id']) == (app_id, idx, group)), None)
            if entry is None:
                entry = {'app_id': app_id, 'instance_idx': idx, 'group_id': group}
                self.task_results.append(entry)
            entry.update(state=state, status=status)
        if selected_config(self.ctx, app_id, idx, group) is not None:
            self._write_history('task', app_id, idx, group, state, status, True)
        else:
            self._write_history('task', app_id, idx, group, state, status)

    def _write_history(self, action: str, *args: object) -> None:
        """审计写入故障不覆盖业务结果；原文件保留并在日志和页面中提示。"""
        if getattr(type(self.ctx), 'execution_history', None) is None:
            return
        try:
            history = self.ctx.execution_history
            if action == 'begin':
                self._report_id = history.begin(*args)
            elif self._report_id:
                getattr(history, action)(self._report_id, *args)
        except (OSError, ValueError, KeyError, StopIteration):
            log.error('执行报告写入失败，原报告文件已保留', exc_info=True)

    def registry_application(
        self,
        factory: ApplicationFactory | list[ApplicationFactory],
    ) -> None:
        """
        注册应用工厂。

        将应用工厂或工厂列表注册到上下文中，后续可以通过app_id创建对应的应用实例。
        同时按工厂的 default_group 和 internal_app 维护两个派生列表。

        Args:
            factory: 应用工厂实例或工厂列表
        """
        factory_list = factory if isinstance(factory, list) else [factory]
        for f in factory_list:
            self._application_factory_map[f.app_id] = f
            if f.internal_app:
                continue
            self.standalone_apps.append(f.app_id)
            if f.default_group:
                self.default_group_apps.append(f.app_id)

    def clear_applications(self) -> None:
        """清空所有已注册的应用工厂

        在刷新应用注册前调用，清空现有的注册信息。
        """
        self._application_factory_map.clear()
        self.default_group_apps.clear()
        self.standalone_apps.clear()

    def clear_application_cache(self) -> None:
        """清理已注册应用工厂缓存的配置和运行记录。

        外置 backend server 与 GUI 是不同进程；GUI 保存 YAML 后，本进程内
        已缓存的 ApplicationConfig / AppRunRecord 不会自动刷新，运行前通过
        这里清理缓存，让后续读取落到最新配置。
        """
        for factory in self._application_factory_map.values():
            factory.clear_cache()

    @property
    def notify_app_map(self) -> dict[str, str]:
        """返回需要通知的应用字典: {app_id: app_name}。

        说明:
            1. 通过工厂的 need_notify 标记判断是否需要通知。
            2. 若应用没有设置 app_name，则使用 app_id 作为值兜底。

        Returns:
            dict[str,str]: need_notify 为 True 的应用映射，按 app_id 排序。
        """
        tmp: list[tuple[str, str]] = []
        for app_id, factory in self._application_factory_map.items():
            if factory.need_notify:
                app_name = factory.app_name or app_id
                tmp.append((app_id, app_name))

        return dict(sorted(tmp, key=lambda x: x[0]))

    def is_app_registered(self, app_id: str) -> bool:
        """
        检查应用是否已注册。

        Args:
            app_id: 应用ID

        Returns:
            bool: 应用是否已注册
        """
        return app_id in self._application_factory_map

    def is_app_internal(self, app_id: str) -> bool:
        """检查应用是否只能由代码固定入口调用。

        未注册应用返回 False，调用方可用 `is_app_registered` 单独区分。
        """
        factory = self._application_factory_map.get(app_id)
        return factory.internal_app if factory else False

    def is_app_standalone_available(self, app_id: str) -> bool:
        """检查应用是否允许通过通用应用列表选择。"""
        factory = self._application_factory_map.get(app_id)
        return factory is not None and not factory.internal_app

    def is_app_need_notify(self, app_id: str) -> bool:
        """
        检查应用是否需要通知。

        Args:
            app_id: 应用ID

        Returns:
            bool: 应用是否需要通知，如果应用未注册则返回False
        """
        factory = self._application_factory_map.get(app_id)
        return factory.need_notify if factory else False

    def get_application(
        self, app_id: str, instance_idx: int, group_id: str
    ) -> Application:
        """
        创建应用实例。

        通过已注册的工厂创建指定参数的应用实例。

        Args:
            app_id: 应用ID
            instance_idx: 账号实例下标
            group_id: 应用组ID，可将应用分组运行

        Returns:
            Application: 创建的应用实例
        """
        if app_id not in self._application_factory_map:
            raise Exception(f"应用未注册 {app_id}")
        factory = self._application_factory_map[app_id]
        return factory.create_application(instance_idx=instance_idx, group_id=group_id)

    def get_application_name(self, app_id: str) -> str:
        """
        获取应用名称

        Args:
            app_id: 应用ID

        Returns:
            str: 应用名称
        """
        if app_id not in self._application_factory_map:
            raise Exception(f"应用未注册 {app_id}")

        return self._application_factory_map[app_id].app_name

    def get_config(
        self,
        app_id: str | None = None,
        instance_idx: int | None = None,
        group_id: str | None = None,
    ) -> CONFIG:
        """
        获取配置实例。

        通过已注册的工厂获取指定参数的应用配置。

        Args:
            app_id: 应用ID 为空时使用当前运行的
            instance_idx: 账号实例下标 为空时使用当前运行的
            group_id: 应用组ID 为空时使用当前运行的，不同应用组可以有不同的应用配置

        Returns:
            ApplicationConfig: 应用配置对象

        Raises:
            Exception: 如果注册应用无需配置(ApplicationFactory.create_config未实现)时，调用本方法会抛出异常
        """
        if app_id is None:
            app_id = self.current_app_id
        if instance_idx is None:
            instance_idx = self.current_instance_idx
        if group_id is None:
            group_id = self.current_group_id

        if app_id is None or instance_idx is None or group_id is None:
            raise Exception("参数不能为空")

        if app_id not in self._application_factory_map:
            raise Exception(f"应用未注册 {app_id}")

        temporary = selected_config(self.ctx, app_id, instance_idx, group_id)
        if temporary is not None:
            return temporary
        factory = self._application_factory_map[app_id]
        return factory.get_config(instance_idx, group_id)

    def get_run_record(
        self,
        app_id: str | None = None,
        instance_idx: int | None = None,
    ) -> RECORD | None:
        """
        获取运行记录实例。

        通过已注册的工厂获取指定参数的应用运行记录。

        Args:
            app_id: 应用ID 为空时使用当前运行的
            instance_idx: 账号实例下标 为空时使用当前运行的

        Returns:
            AppRunRecord | None: 运行记录对象；应用没有记录时返回 None

        Raises:
            Exception: 应用未注册、参数为空或运行记录创建失败时抛出异常
        """
        if app_id is None:
            app_id = self.current_app_id
        if instance_idx is None:
            instance_idx = self.current_instance_idx

        if app_id is None or instance_idx is None:
            raise Exception("参数不能为空")

        if app_id not in self._application_factory_map:
            raise Exception(f"应用未注册 {app_id}")

        factory = self._application_factory_map[app_id]
        return factory.get_run_record(instance_idx)

    @property
    def is_context_stop(self) -> bool:
        """
        检查上下文是否处于停止状态。

        Returns:
            bool: 是否处于停止状态
        """
        return self._run_state == ApplicationRunContextStateEnum.STOP

    @property
    def is_context_running(self) -> bool:
        """
        检查上下文是否处于运行状态。

        Returns:
            bool: 是否处于运行状态
        """
        return self._run_state == ApplicationRunContextStateEnum.RUNNING

    @property
    def is_context_pause(self) -> bool:
        """
        检查上下文是否处于暂停状态。

        Returns:
            bool: 是否处于暂停状态
        """
        return self._run_state == ApplicationRunContextStateEnum.PAUSE

    def _create_run_result(
        self,
        finish_reason: RunFinishReason,
        app_id: str | None = None,
        instance_idx: int | None = None,
        group_id: str | None = None,
    ) -> ApplicationRunResult:
        """创建运行结果对象。"""
        execution = self._execution
        status = (self.last_application_result.status or '') if self.last_application_result else ''
        # 异常或停止时，尚未收口的子项与持久报告使用相同终态。
        unfinished = 'stopped' if finish_reason == RunFinishReason.STOPPED else 'failed'
        tasks = tuple(TaskOutcome(
            str(item['app_id']), int(item['instance_idx']), str(item['group_id']),
            unfinished if item['state'] == 'running' else str(item['state']),
            status if item['state'] == 'running' else str(item['status']),
        ) for item in self.task_results)
        return ApplicationRunResult(
            finish_reason=finish_reason,
            app_id=((execution.app_id if execution else self.current_app_id) if app_id is None else app_id) or '',
            instance_idx=(execution.instance_idx if execution else self.current_instance_idx) if instance_idx is None else instance_idx,
            group_id=(execution.group_id if execution else self.current_group_id) if group_id is None else group_id,
            status=status,
            report_id=self._report_id,
            run_id=execution.run_id if execution else '',
            operation_result=self.last_application_result,
            task_results=tasks,
        )

    def _finish_running(
        self,
        result: ApplicationRunResult,
        dispatch_event: bool = True,
    ) -> ApplicationRunResult:
        """统一收口运行结束逻辑。"""
        with self._state_lock:
            if self.is_context_stop:
                if self.last_run_result is None:
                    self.last_run_result = result
                return self.last_run_result

            self.last_run_result = result
            if self.is_context_running:
                self.switch_context_pause_and_run()

            self._run_state = ApplicationRunContextStateEnum.STOP
            if dispatch_event:
                self.event_bus.dispatch_event(
                    ApplicationRunContextStateEventEnum.STOP, result
                )
            return result

    def start_running(self) -> bool:
        """
        开始运行。

        将上下文状态设置为运行，初始化控制器并发送开始事件。
        只有在停止状态下才能开始运行。

        Returns:
            bool: 是否成功开始运行
        """
        with self._state_lock:
            if self._shutting_down:
                return False
            if self._starting_thread_id is not None:
                return False
            if self._execution_lock.locked():
                if (self._execution is None or self._execution.thread_id != get_ident()
                        or self._cancel_requested.is_set()):
                    return False
            else:
                # 保留调试 Operation 直接 start/stop 的既有调用方式。
                self._cancel_requested.clear()
                self.last_run_result = None
            if not self.is_context_stop:
                log.error("请先结束其他运行中的功能 再启动")
                return False
            if self.ctx.controller is None:
                log.error("未初始化控制器")
                return False
            self._starting_thread_id = get_ident()

        # 控制器初始化不能占有状态锁，停止请求应立即生效。
        try:
            if self.ctx.controller.init_before_context_run():
                with self._state_lock:
                    if self._cancel_requested.is_set() or self._shutting_down or not self.is_context_stop:
                        return False
                    self.last_run_result = None
                    self._run_state = ApplicationRunContextStateEnum.RUNNING
                    self.event_bus.dispatch_event(
                        ApplicationRunContextStateEventEnum.START, self._run_state
                    )
                    return True
            log.error("运行前初始化失败")
            return False
        finally:
            with self._state_lock:
                self._starting_thread_id = None

    def stop_running(self) -> ApplicationRunResult:
        """
        停止运行。

        将上下文状态设置为停止，如果正在运行则先暂停，然后发送停止事件。
        已经停止时返回首次收口结果，不重复发送停止事件或覆盖结束原因。
        """
        with self._state_lock:
            if not self._cancel_requested.is_set():
                self._stop_generation += 1
            self._cancel_requested.set()
            result = self._create_run_result(RunFinishReason.STOPPED)
            if self.is_context_stop and self._execution_lock.locked() and self.last_run_result is None:
                self.last_run_result = result
                self.event_bus.dispatch_event(ApplicationRunContextStateEventEnum.STOP, result)
                return result
            return self._finish_running(result)

    @property
    def stop_generation(self) -> int:
        """停止请求序号，宿主无需等待异步 STOP 消息即可撤销旧队列。"""
        with self._state_lock:
            return self._stop_generation

    def stop_submission(self, future: Future[ApplicationRunResult]) -> bool:
        """仅停止指定提交；旧适配器的停止不能影响后来的运行。"""
        with self._state_lock:
            if not self.is_submission_active(future):
                return False
            self.stop_running()
            return True

    def is_submission_active(self, future: Future[ApplicationRunResult] | None) -> bool:
        """用于适配器隔离进度和停止操作，不把旧请求关联到新运行。"""
        with self._state_lock:
            return (future is not None and self._execution is not None
                    and self._execution.future is future)

    def monitor_tasks(self) -> tuple[TaskOutcome, ...] | None:
        """兼容只读取正在执行的任务列表的调用方。"""
        frame = self.monitor_frame()
        return None if frame is None else frame.tasks

    def monitor_frame(self) -> RunMonitorFrame | None:
        """一次非阻塞读取，避免界面刚读完任务又遇到收尾写盘，或混用两轮结果。"""
        if not self._state_lock.acquire(blocking=False):
            return None
        try:
            execution = self._execution
            busy = self.is_busy
            tasks = tuple(TaskOutcome(
                str(item['app_id']), int(item['instance_idx']), str(item['group_id']),
                str(item['state']), str(item['status']),
            ) for item in self.task_results) if execution else ()
            return RunMonitorFrame(
                run_id=execution.run_id if execution else None, current_app_id=self.current_app_id,
                run_status_text=self.run_status_text, is_busy=busy, is_context_running=self.is_context_running,
                is_context_pause=self.is_context_pause, is_context_stop=self.is_context_stop,
                tasks=tasks, last_run_result=None if busy else self.last_run_result,
            )
        finally:
            self._state_lock.release()

    def submission_progress(self, future: Future[ApplicationRunResult] | None) -> dict[str, object] | None:
        """读取指定提交的本地进度。收尾占锁时略过当前帧，避免界面等待磁盘。"""
        if not self._state_lock.acquire(blocking=False):
            return None
        try:
            session = self._execution
            if future is None or session is None or session.future is not future:
                return None
            return {'phase': self.run_phase.value, 'instance_idx': session.instance_idx,
                    'report_id': self._report_id, 'run_id': session.run_id,
                    'tasks': [item.copy() for item in self.task_results]}
        finally:
            self._state_lock.release()

    def execution_snapshot(self) -> dict[str, object]:
        """原子读取根运行身份，供外部入口确认后操作时核对，避免误认下一次运行。"""
        with self._state_lock:
            session = self._execution
            return {
                'run_id': session.run_id if session is not None else None,
                'app_id': session.app_id if session is not None else self.current_app_id,
                'instance_idx': session.instance_idx if session is not None else self.current_instance_idx,
                'phase': self.run_phase.value, 'busy': self.is_busy,
                'status': self.run_status_text,
            }

    def control_execution(self, run_id: str, instance_idx: int, action: str) -> bool:
        """身份和动作在同一锁内校验；过期确认不能停止、暂停或恢复新任务。"""
        with self._state_lock:
            session = self._execution
            if session is None or session.run_id != run_id or session.instance_idx != instance_idx:
                return False
            if action == 'stop':
                self.stop_running()
                return True
            expected = {'pause': RunPhase.RUNNING, 'resume': RunPhase.PAUSED}.get(action)
            if expected is not None and self.run_phase == expected:
                self.switch_context_pause_and_run()
                return True
            return False

    def switch_context_pause_and_run(self) -> None:
        """
        切换暂停和运行状态。

        根据当前状态在暂停和运行之间切换，并发送相应的事件。
        """
        with self._state_lock:
            if self._run_state == ApplicationRunContextStateEnum.RUNNING:
                log.info("暂停运行")
                self._run_state = ApplicationRunContextStateEnum.PAUSE
                self.event_bus.dispatch_event(
                    ApplicationRunContextStateEventEnum.PAUSE, self._run_state
                )
            elif self._run_state == ApplicationRunContextStateEnum.PAUSE:
                log.info("恢复运行")
                self._run_state = ApplicationRunContextStateEnum.RUNNING
                self.event_bus.dispatch_event(
                    ApplicationRunContextStateEventEnum.RESUME, self._run_state
                )

    @property
    def run_phase(self) -> RunPhase:
        """区分执行循环停止与线程真正退出，避免准备和收尾显示空闲。"""
        with self._state_lock:
            if self._execution is not None and self._execution.finalizing:
                return RunPhase.FINALIZING
            if self._execution_lock.locked() or self._starting_thread_id is not None:
                if self._cancel_requested.is_set():
                    return RunPhase.STOPPING
                if self.is_context_stop:
                    return RunPhase.PREPARING
            if self.is_context_running:
                return RunPhase.RUNNING
            if self.is_context_pause:
                return RunPhase.PAUSED
            return RunPhase.IDLE

    @property
    def run_status_text(self) -> str:
        return gt({
            RunPhase.IDLE: '空闲', RunPhase.PREPARING: '准备中',
            RunPhase.RUNNING: '运行中', RunPhase.PAUSED: '暂停中',
            RunPhase.STOPPING: '停止中', RunPhase.FINALIZING: '收尾中',
        }[self.run_phase])

    @property
    def is_busy(self) -> bool:
        """是否仍有初始化、运行、暂停或收尾中的任务。"""
        with self._state_lock:
            return (self._execution_lock.locked() or self._starting_thread_id is not None
                    or not self.is_context_stop)

    def _claim_execution(self, app_id: str, instance_idx: int, group_id: str) -> bool:
        """原子取得运行权，拒绝时不改变正在运行的任务。"""
        with self._state_lock:
            if (self._shutting_down or self._starting_thread_id is not None
                    or not self._execution_lock.acquire(blocking=False)):
                return False
            if not self.is_context_stop:
                self._execution_lock.release()
                return False
            self._cancel_requested.clear()
            self.last_run_result = None
            self.last_application_result = None
            self.task_results = []
            self._report_id = None
            self.current_app_id = app_id
            self.current_instance_idx = instance_idx
            self.current_group_id = group_id
            self._execution = ExecutionSession(app_id, instance_idx, group_id)
            return True

    def run_application(
        self,
        app_id: str,
        instance_idx: int,
        group_id: str,
        init_timeout: int = 60,
        single_instance: bool = False,
        *,
        prepare: Callable[[], int | None] | None = None,
    ) -> ApplicationRunResult:
        """
        同步运行指定的应用。

        设置当前运行信息，创建应用实例并执行，最后清理运行状态。

        Args:
            app_id: 应用ID
            instance_idx: 账号实例下标
            group_id: 应用组ID，可将应用分组运行
            init_timeout: 等待初始化的超时时间(秒)
            single_instance: 临时限制蕾米埃尔小助手只运行指定账号，不修改持久配置
            prepare: 取得运行权后刷新配置，可返回刷新后的账号下标

        Returns:
            ApplicationRunResult: 应用运行结束结果。
        """
        if not self._claim_execution(app_id, instance_idx, group_id):
            return ApplicationRunResult(
                RunFinishReason.NOT_STARTED, app_id, instance_idx, group_id,
                status='已有任务正在运行或程序正在退出',
            )
        return self._run_claimed_application(
            app_id, instance_idx, group_id, init_timeout, single_instance, prepare
        )

    def _run_claimed_application(
        self,
        app_id: str,
        instance_idx: int,
        group_id: str,
        init_timeout: int,
        single_instance: bool,
        prepare: Callable[[], int | None] | None = None,
    ) -> ApplicationRunResult:
        """应用与独立操作共用准备、异常及收尾边界。"""
        return self._run_claimed_execution(
            lambda idx: self._execute_claimed_application(
                app_id, idx, group_id, init_timeout, single_instance
            ),
            single_instance, prepare,
        )

    def _run_claimed_execution(
        self,
        execute: Callable[[int], RunFinishReason],
        single_instance: bool = False,
        prepare: Callable[[], int | None] | None = None,
    ) -> ApplicationRunResult:
        """所有外部调用及配置访问都在释放运行权的保护范围内。"""
        with self._state_lock:
            execution = self._execution
            if execution is None:
                raise RuntimeError('执行前未取得运行权')
            execution.thread_id = get_ident()
        finish_reason = RunFinishReason.NOT_STARTED
        old_instance_indices: list[int] | None = None
        restore_scope = False
        try:
            if not self._cancel_requested.is_set() and prepare is not None:
                refreshed_idx = prepare()
                if refreshed_idx is not None:
                    if type(refreshed_idx) is not int or refreshed_idx < 1:
                        raise ValueError('准备阶段返回了无效账号下标')
                    with self._state_lock:
                        execution.instance_idx = refreshed_idx
                        self.current_instance_idx = refreshed_idx
            if single_instance:
                old_instance_indices = self.ctx.one_dragon_config.temp_instance_indices
                restore_scope = True
            self._write_history('begin', execution.app_id, execution.instance_idx, execution.group_id)
            finish_reason = (RunFinishReason.STOPPED if self._cancel_requested.is_set()
                             else execute(execution.instance_idx))
        except Exception as e:
            finish_reason = RunFinishReason.FAILED
            log.error("运行 %s 失败", execution.app_id, exc_info=True)
            # 异常时固化失败终态，避免 last_application_result 留 None 被误判为成功。
            self.last_application_result = OperationResult(
                success=False, status=f'执行异常: {e}'
            )
        finally:
            with self._state_lock:
                execution.finalizing = True
            try:
                if restore_scope:
                    self.ctx.one_dragon_config.set_temp_instance_indices(old_instance_indices)
            except Exception as error:
                finish_reason = RunFinishReason.FAILED
                previous_status = self.last_application_result.status if self.last_application_result else ''
                self.last_application_result = OperationResult(
                    False, f'{previous_status or ""}；恢复临时账号运行范围失败：{error}'.lstrip('；')
                )
                log.error('恢复临时账号运行范围失败', exc_info=True)
            try:
                with self._state_lock:
                    if self._cancel_requested.is_set():
                        finish_reason = RunFinishReason.STOPPED
                    # 最终结果重新创建，不能修改已发出的 STOP 事件对象。
                    run_result = self._create_run_result(finish_reason)
                    self.last_run_result = run_result
                    self._finish_running(run_result)
                    self._write_history('finish', run_result.finish_reason.value.lower(), run_result.status)
            finally:
                with self._state_lock:
                    self._release_execution()
            self.event_bus.dispatch_event(ApplicationRunContextStateEventEnum.FINISHED, run_result)

        return run_result

    def _release_execution(self) -> None:
        """在状态锁内释放该次运行，清理展示和进度句柄。"""
        self.current_app_id = None
        self.current_instance_idx = None
        self.current_group_id = None
        self.current_application = None
        self._execution = None
        self._execution_lock.release()

    def _execute_claimed_application(
        self,
        app_id: str,
        instance_idx: int,
        group_id: str,
        init_timeout: int,
        single_instance: bool,
    ) -> RunFinishReason:
        """执行主体只返回原因，由外层统一决定终态和释放运行权。"""
        deadline = time.monotonic() + init_timeout
        while not self.ctx.ready_for_application:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                log.error('等待应用 %s 初始化超时', app_id)
                self.last_application_result = OperationResult(False, '等待应用初始化超时，请检查启动日志')
                return RunFinishReason.NOT_STARTED
            if self._cancel_requested.wait(min(1.0, remaining)):
                return RunFinishReason.STOPPED
        if self._cancel_requested.is_set():
            return RunFinishReason.STOPPED
        if not self.is_app_registered(app_id):
            log.error('应用 %s 未注册', app_id)
            self.last_application_result = OperationResult(False, f'应用未注册：{app_id}')
            return RunFinishReason.NOT_STARTED
        if self.ctx.current_instance_idx != instance_idx:
            if active_selection(self.ctx) is not None:
                self.last_application_result = OperationResult(False, '账号已经切换，本次清单未启动')
                return RunFinishReason.NOT_STARTED
            self.ctx.switch_instance(instance_idx)
        if single_instance:
            self.ctx.one_dragon_config.set_temp_instance_indices([instance_idx])
        issues = self.get_application_issues(app_id, instance_idx, group_id)
        if issues:
            status = '；'.join(item.message for item in issues)
            skippable = all(item.can_skip_task for item in issues)
            self.last_application_result = OperationResult(False, status, {
                'issues': [asdict(item) for item in issues], 'configuration_skipped': skippable,
            })
            self.record_task_result(app_id, 'skipped' if skippable else 'blocked', status, group_id)
            return RunFinishReason.NOT_STARTED
        is_group = app_id == 'one_dragon' or app_id.startswith('group_')
        if is_group:
            for issue in self.get_group_issues(instance_idx, group_id):
                name = self.get_application_name(issue.app_id) if self.is_app_registered(issue.app_id) else issue.app_id
                log.warning('运行前检查：账号 %s 应用组 %s 任务 %s（%s）：%s',
                            instance_idx, group_id, name, issue.app_id, issue.message)
        if self._cancel_requested.is_set():
            return RunFinishReason.STOPPED
        if not self.start_running():
            self.last_application_result = OperationResult(False, '运行前初始化失败，请检查游戏窗口与控制器')
            return RunFinishReason.NOT_STARTED
        app = self.get_application(app_id, instance_idx, group_id)
        self.current_application = app
        if self._cancel_requested.is_set():
            return RunFinishReason.STOPPED
        if not is_group:
            self.record_task_result(app_id, 'running', group_id=group_id)
        self.last_application_result = app.execute()
        if not is_group:
            self.record_task_result(
                app_id, 'stopped' if self._cancel_requested.is_set() else ('succeeded' if self.last_application_result.success else 'failed'),
                self.last_application_result.status or '', group_id,
            )
        return (
            RunFinishReason.COMPLETED
            if self.last_application_result.success
            else RunFinishReason.FAILED
        )

    def run_application_async(
        self,
        app_id: str,
        instance_idx: int,
        group_id: str,
        init_timeout: int = 60,
    ) -> bool:
        """
        异步运行指定的应用。

        使用线程池在后台运行应用，不阻塞主线程。
        只有在上下文处于停止状态时才能启动异步运行。

        Args:
            app_id: 应用ID
            instance_idx: 账号实例下标
            group_id: 应用组ID，可将应用分组运行
            init_timeout: 等待初始化的超时时间(秒)

        Returns:
            bool: 是否成功提交到线程池（不关心运行结果）
        """
        return self.submit_application(app_id, instance_idx, group_id, init_timeout) is not None

    def submit_application(
        self,
        app_id: str,
        instance_idx: int,
        group_id: str,
        init_timeout: int = 60,
        single_instance: bool = False,
        *,
        prepare: Callable[[], int | None] | None = None,
        expected_stop_generation: int | None = None,
    ) -> Future[ApplicationRunResult] | None:
        """提交前取得运行权；返回 Future，供定时服务可靠观察最终结果。"""
        if not self.is_app_registered(app_id):
            return None
        return self._submit_execution(
            app_id, instance_idx, group_id,
            lambda: self._run_claimed_application(
                app_id, instance_idx, group_id, init_timeout, single_instance, prepare
            ),
            expected_stop_generation,
        )

    def submit_selection(
        self, selection: ApplicationSelection, *, expected_stop_generation: int,
    ) -> Future[ApplicationRunResult] | None:
        """同一次确认只占用一次运行权、一个账号和一份逐项报告。"""
        if (selection.account != self.ctx.current_instance_idx or not self.ctx.ready_for_application
                or not self.is_app_registered(ONE_DRAGON_APP_ID)
                or not set(selection.app_ids).issubset(self.default_group_apps)):
            return None

        def execute(account: int) -> RunFinishReason:
            with selection_scope(self.ctx, selection):
                return self._execute_claimed_application(ONE_DRAGON_APP_ID, account, DEFAULT_GROUP_ID, 60, True)

        return self._submit_execution(
            ONE_DRAGON_APP_ID, selection.account, DEFAULT_GROUP_ID,
            lambda: self._run_claimed_execution(execute, single_instance=True), expected_stop_generation,
        )

    def submit_operation(
        self,
        factory: Callable[[], Operation],
        operation_id: str,
        instance_idx: int,
        group_id: str,
    ) -> Future[ApplicationRunResult] | None:
        """独立 Operation 使用同一运行权和执行器，不自行 start/stop 生命周期。"""
        return self._submit_execution(
            operation_id, instance_idx, group_id,
            lambda: self._run_claimed_execution(
                lambda idx: self._execute_claimed_operation(factory, idx)
            ),
        )

    def _execute_claimed_operation(self, factory: Callable[[], Operation], instance_idx: int) -> RunFinishReason:
        """构造与执行操作也受停止检查保护，正常返回不伪装成人工停止。"""
        if not self.ctx.ready_for_application:
            self.last_application_result = OperationResult(False, '应用尚未初始化完成')
            return RunFinishReason.NOT_STARTED
        if self.ctx.current_instance_idx != instance_idx:
            self.ctx.switch_instance(instance_idx)
        if self._cancel_requested.is_set():
            return RunFinishReason.STOPPED
        if not self.start_running():
            self.last_application_result = OperationResult(False, '运行前初始化失败，请检查游戏窗口与控制器')
            return RunFinishReason.NOT_STARTED
        operation = factory()
        self.current_application = operation
        if self._cancel_requested.is_set():
            return RunFinishReason.STOPPED
        self.last_application_result = operation.execute()
        return RunFinishReason.COMPLETED if self.last_application_result.success else RunFinishReason.FAILED

    def _submit_execution(
        self, app_id: str, instance_idx: int, group_id: str,
        runner: Callable[[], ApplicationRunResult],
        expected_stop_generation: int | None = None,
    ) -> Future[ApplicationRunResult] | None:
        """提交和绑定 Future 在同一状态锁内完成，避免取消误认下一次运行。"""
        with self._state_lock:
            if expected_stop_generation is not None and expected_stop_generation != self._stop_generation:
                return None
            if not self._claim_execution(app_id, instance_idx, group_id):
                return None
            try:
                future = self._executor.submit(runner)
            except Exception:
                self._release_execution()
                raise
            self._execution.future = future
            future.add_done_callback(self._on_submitted_application_done)
            return future

    def _on_submitted_application_done(self, future: Future[ApplicationRunResult]) -> None:
        """待执行 Future 被取消时也释放运行权；正常结果沿用原日志处理。"""
        if not future.cancelled():
            thread_utils.handle_future_result(future)
            return
        with self._state_lock:
            if self._execution is None or self._execution.future is not future:
                return
            result = self.last_run_result or self._create_run_result(RunFinishReason.STOPPED)
            self.last_run_result = result
            self._release_execution()
        self.event_bus.dispatch_event(ApplicationRunContextStateEventEnum.FINISHED, result)

    def check_and_update_all_run_record(self, instance_idx: int) -> None:
        """
        检查并刷新账号实例下的所有运行记录
        Args:
            instance_idx: 账号实例下标
        """
        for app_id in self._application_factory_map:
            run_record = self.get_run_record(app_id=app_id, instance_idx=instance_idx)
            if run_record is not None:
                run_record.check_and_update_status()

    def after_app_shutdown(self) -> None:
        """
        整个脚本运行结束后的清理

        关闭应用运行上下文，包括停止当前运行任务、清除运行状态。
        """
        # 首先停止当前运行的应用，清除运行状态
        with self._state_lock:
            self._shutting_down = True
            if self.is_busy:
                self.stop_running()

        # 关闭执行器
        # 已取得运行权的唯一待执行任务必须进入收尾，不能直接取消 Future 遗留锁。
        self._executor.shutdown(wait=False, cancel_futures=False)
