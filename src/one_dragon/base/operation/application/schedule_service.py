"""不依赖 Qt 的定时调度；所有方法由同一宿主线程调用。"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from concurrent.futures import CancelledError, Future
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from one_dragon.base.config.schedule_config import ScheduleConfig, ScheduleTask
from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult,
)


@dataclass(slots=True)
class _PendingTask:
    """已持久领取、等待运行权的请求。"""

    task: ScheduleTask
    revision: int
    launch_error: str | None = None


class ScheduleService:
    """当前分钟触发，忙碌时排队或跳过，不补跑离线期间的计划。"""

    def __init__(self, config: ScheduleConfig, launch: Callable[[ScheduleTask], Future[Any] | None], is_busy: Callable[[], bool], clock: Callable[[], datetime] = datetime.now) -> None:
        """launch 返回 None 仅表示临时未获得运行权；无效目标和实际故障应抛异常。"""
        self.config: ScheduleConfig = config
        self._launch: Callable[[ScheduleTask], Future[Any] | None] = launch
        self._is_busy: Callable[[], bool] = is_busy
        self._clock: Callable[[], datetime] = clock
        self._last_minute: datetime = self._minute(clock())
        self._pending: deque[_PendingTask] = deque()
        self._running: tuple[_PendingTask, Future[Any]] | None = None
        self._stopped: bool = False
        self._one_time: Future[ApplicationRunResult] | None = None
        self._recovered: bool = False

    @staticmethod
    def _minute(now: datetime) -> datetime:
        """归一化到分钟，避免同一分钟反复触发。"""
        return now.replace(second=0, microsecond=0)

    @property
    def tasks(self) -> list[ScheduleTask]:
        """返回配置中的计划副本。"""
        return self.config.tasks

    @property
    def pending_count(self) -> int:
        """返回尚未启动的请求数。"""
        return len(self._pending)

    def pending_for(self, instance_idx: int) -> int:
        """只统计指定账号的等待请求。"""
        return sum(request.task.instance_idx == instance_idx for request in self._pending)

    @property
    def running_task_id(self) -> str | None:
        """返回本服务持有的执行请求，线程收尾前一直占用。"""
        return self._running[0].task.id if self._running else None

    @staticmethod
    def _at(task: ScheduleTask, now: datetime) -> datetime:
        """构造计划当天的本地时间，沿用宿主时钟的时区。"""
        hour, minute = map(int, task.time.split(':'))
        return now.replace(hour=hour, minute=minute, second=0, microsecond=0)

    @staticmethod
    def _already_claimed(task: ScheduleTask, at: datetime) -> bool:
        """时间倒退后也不重放此前已经领取的时间槽。"""
        return bool(task.last_trigger_at and datetime.fromisoformat(task.last_trigger_at).timestamp() >= at.timestamp())

    @classmethod
    def _slot(cls, task: ScheduleTask, now: datetime) -> datetime | None:
        """只匹配当前分钟，不查询离线期间的过期时间槽。"""
        at = cls._at(task, now)
        if not task.enabled or cls._minute(now) != at:
            return None
        if task.repeat == 'weekly' and now.isoweekday() not in task.weekdays:
            return None
        if task.repeat == 'once' and task.date != now.date().isoformat():
            return None
        return at

    @classmethod
    def next_run(cls, task: ScheduleTask, now: datetime) -> datetime | None:
        """计算严格晚于当前时刻的下一次执行，仅用于展示。"""
        if not task.enabled:
            return None
        if task.repeat == 'once':
            at = cls._at(task, datetime.fromisoformat(task.date).replace(tzinfo=now.tzinfo))
            return at if at > now and not cls._already_claimed(task, at) else None
        for offset in range(8):
            at = cls._at(task, now + timedelta(days=offset))
            if at <= now or cls._already_claimed(task, at):
                continue
            if task.repeat == 'daily' or at.isoweekday() in task.weekdays:
                return at
        return None

    def _record(self, task_id: str, status: str, message: str) -> None:
        """保存结果；写入失败直接交给宿主展示，不吞掉错误。"""
        self.config.update_runtime(task_id, last_status=status, last_message=message)

    def _recover_previous_process(self) -> None:
        """首次使用时收口旧进程的活动状态，不恢复或重跑旧请求。"""
        if self._recovered:
            return
        if self.config.load_error:
            raise ValueError(self.config.load_error)
        for task in self.tasks:
            if task.last_status in ('queued', 'running'):
                self._record(task.id, 'interrupted', '上次运行已中断，未恢复上次排队或运行的任务')
        # 所有状态成功落盘后才允许新启动；失败则在下次调用时继续恢复。
        self._recovered = True

    def _collect_result(self) -> None:
        """只在宿主线程收口 Future，不在回调线程修改 YAML。"""
        if self._running is None or not self._running[1].done():
            return
        request, future = self._running
        try:
            result = future.result()
        except CancelledError:
            status, message = 'cancelled', '任务在启动前被取消'
        except Exception as error:
            status, message = 'failed', f'任务执行异常：{error}'
        else:
            if isinstance(result, ApplicationRunResult):
                reason = result.outcome
            else:
                # 兼容只返回结束原因的旧宿主。显式返回的业务失败仍必须生效。
                raw = getattr(result, 'finish_reason', None)
                reason = str(getattr(raw, 'value', raw)).lower()
                operation = getattr(result, 'operation_result', None)
                data = getattr(operation, 'data', None)
                if reason == 'completed' and hasattr(result, 'operation_result') and getattr(operation, 'success', None) is not True:
                    reason = 'failed'
                if reason == 'not_started' and isinstance(data, dict) and data.get('configuration_skipped') is True:
                    reason = 'skipped'
            status, message = {
                'completed': ('completed', '任务已完成'),
                'partial': ('partial', '部分完成，另有任务跳过或未执行'),
                'skipped': ('skipped', '本次任务已跳过'),
                'stopped': ('cancelled', '任务已停止'),
                'failed': ('failed', '任务失败或未取得成功结果'),
                'not_started': ('failed', '任务未能启动'),
            }.get(reason, ('failed', f'无法识别任务执行结果：{reason}'))
            detail = getattr(result, 'status', '')
            if isinstance(detail, str) and detail:
                message = f'{message}：{detail}'
        # 删除后不复活计划；编辑后的新计划也不继承旧请求的结果。
        if self.config.revision(request.task.id) == request.revision:
            self._record(request.task.id, status, message)
        self._running = None

    def _reconcile_pending(self) -> None:
        """移除已经编辑、禁用或删除的旧请求。"""
        for request in tuple(self._pending):
            task_id = request.task.id
            current = self.config.get_task(task_id)
            if current is not None and self.config.revision(task_id) == request.revision:
                continue
            if current is not None:
                self._record(task_id, 'cancelled', '计划已修改或禁用，已取消此前排队的执行')
            self._pending.remove(request)

    def _busy(self) -> bool:
        """Future 与应用上下文均已空闲时才允许交出运行请求。"""
        if self._one_time is not None and self._one_time.done():
            self._one_time = None
        return self._running is not None or self._one_time is not None or self._is_busy()

    def run_selection(self, launch: Callable[[], Future[ApplicationRunResult] | None]) -> Future[ApplicationRunResult]:
        """已确认清单只尝试一次，不插队、不持久化、不在稍后自动重放。"""
        if self._stopped:
            raise ValueError('调度器正在关闭，本次没有启动')
        self._recover_previous_process()
        self._collect_result()
        self._reconcile_pending()
        if self._pending or self._busy():
            raise ValueError('已有任务在运行或排队，等它结束后再点开始')
        future = launch()
        if future is None:
            raise ValueError('运行条件已改变，本次没有启动，请重新检查')
        self._one_time = future
        return future

    def _claim(self, task: ScheduleTask, at: datetime | None) -> bool:
        """先持久化触发记录，再加入等待队列，失败时不启动。"""
        running = self.running_task_id == task.id
        if running or any(item.task.id == task.id for item in self._pending):
            if at is not None:
                self.config.update_runtime(
                    task.id, last_status=task.last_status or ('running' if running else 'queued'),
                    last_message='本计划仍在运行，已合并此次触发' if running else '本计划已在排队，已合并此次触发',
                    last_trigger_at=at.isoformat(), enabled=False if task.repeat == 'once' else None,
                )
            return False
        busy = self._busy() or bool(self._pending)
        skip = busy and task.busy_policy == 'skip'
        self.config.update_runtime(
            task.id,
            last_status='skipped' if skip else 'queued',
            last_message='已有任务正在运行，已按配置跳过本次计划' if skip else '等待运行',
            last_trigger_at=at.isoformat() if at is not None else None,
            enabled=False if task.repeat == 'once' else None,
        )
        if skip:
            return False
        self._pending.append(_PendingTask(task, self.config.revision(task.id)))
        return True

    def _drain(self) -> None:
        """按配置顺序交出一个请求，等待 Future 完成后再执行后续项。"""
        while self._pending and not self._busy() and not self._stopped:
            request = self._pending[0]
            if request.launch_error is not None:
                # 写入失败保留结果，下次只重试落盘，不再调用启动入口。
                self._record(request.task.id, 'failed', request.launch_error)
                self._pending.popleft()
                continue
            self._record(request.task.id, 'running', '任务正在运行')
            try:
                future = self._launch(request.task)
                if future is not None and not isinstance(future, Future):
                    raise TypeError('任务启动入口必须返回 Future 或 None')
            except Exception as error:
                request.launch_error = f'任务启动失败：{error}'
                continue
            else:
                if future is None:
                    if request.task.busy_policy == 'skip':
                        self._record(request.task.id, 'skipped', '提交时运行权已被占用，已按配置跳过本次计划')
                        self._pending.popleft()
                        continue
                    self._record(request.task.id, 'queued', '提交时运行权已被占用，保留原顺序等待运行')
                    break
                self._running = (request, future)
                self._pending.popleft()

    def _expire_once(self, task: ScheduleTask, now: datetime) -> None:
        """过期一次性任务保留在列表中，明确说明没有执行。"""
        if not task.enabled or task.repeat != 'once':
            return
        at = self._at(task, datetime.fromisoformat(task.date).replace(tzinfo=now.tzinfo))
        if at < self._minute(now):
            self.config.update_runtime(task.id, last_status='expired', last_message='计划时间已过，未补跑此次任务', enabled=False)

    def tick(self, now: datetime | None = None) -> None:
        """收口结果并检查当前分钟；程序启动所在分钟不自动执行。"""
        self._recover_previous_process()
        self._collect_result()
        self._reconcile_pending()
        if self._stopped:
            return
        if self.config.load_error:
            raise ValueError(self.config.load_error)
        now = self._clock() if now is None else now
        minute = self._minute(now)
        if minute != self._last_minute:
            for task in self.tasks:
                self._expire_once(task, now)
                at = self._slot(task, now)
                if at is not None and not self._already_claimed(task, at):
                    self._claim(task, at)
            # 本分钟有写入失败时允许下次 tick 重试；已领取的项不会重复入队。
            self._last_minute = minute
        self._drain()

    def run_now(self, task_id: str) -> bool:
        """手动执行；若恰好到点，则同时消费对应的自动触发时间槽。"""
        if self._stopped:
            return False
        self._recover_previous_process()
        self._collect_result()
        self._reconcile_pending()
        task = self.config.get_task(task_id)
        if task is None or self.running_task_id == task_id:
            return False
        now = self._clock()
        # 手动运行允许禁用的计划，匹配时间槽时暂不检查 enabled。
        task.enabled = True
        at = self._slot(task, now)
        if task.repeat == 'once':
            at = self._at(task, datetime.fromisoformat(task.date).replace(tzinfo=now.tzinfo))
        accepted = self._claim(task, at)
        self._drain()
        return accepted

    def cancel_pending(self, task_id: str | None = None) -> int:
        """取消尚未启动的请求；停止正在执行的应用由宿主负责。"""
        cancelled = 0
        for request in tuple(self._pending):
            if task_id is not None and request.task.id != task_id:
                continue
            self._record(request.task.id, 'cancelled', '已取消排队的任务')
            self._pending.remove(request)
            cancelled += 1
        return cancelled

    def upsert(self, task: ScheduleTask) -> None:
        """保存计划并立即取消该计划此前的等待请求。"""
        self.config.upsert(task)
        self._reconcile_pending()

    def remove(self, task_id: str) -> None:
        """删除计划并立即移除尚未启动的请求。"""
        self.config.remove(task_id)
        self._reconcile_pending()

    def set_enabled(self, task_id: str, enabled: bool) -> None:
        """切换启用状态并取消此前的等待请求。"""
        self.config.set_enabled(task_id, enabled)
        self._reconcile_pending()

    def shutdown(self) -> None:
        """禁止后续启动并取消队列；不强行中断宿主的运行线程。"""
        self._stopped = True
        self.cancel_pending()
