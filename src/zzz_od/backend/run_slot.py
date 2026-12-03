"""HTTP / MCP 的运行状态适配器，执行权归 ApplicationRunContext。"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import CancelledError, Future
from datetime import datetime
from enum import StrEnum
from threading import RLock
from typing import TYPE_CHECKING

from one_dragon.base.operation.application.application_const import DEFAULT_GROUP_ID
from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult,
    RunFinishReason,
)
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.utils.log_utils import log
from zzz_od.backend.schemas import RunStatusResult

if TYPE_CHECKING:
    from one_dragon.base.operation.operation import Operation
    from zzz_od.context.zzz_context import ZContext


class RunState(StrEnum):
    """兼容现有后端状态；停止后的退出阶段仍返回 running。"""

    IDLE = 'idle'
    RUNNING = 'running'
    SUCCESS = 'success'
    FAILED = 'failed'
    STOPPED = 'stopped'


class RunType(StrEnum):
    """运行单元类型，两者共享核心生命周期。"""

    APPLICATION = 'application'
    OPERATION = 'operation'


class RunSlot:
    """保留后端接口及 Future[OperationResult]，不另建执行线程或控制生命周期。"""

    def __init__(self, ctx: ZContext, thread_name_prefix: str = 'zzz_backend_run') -> None:
        """thread_name_prefix 保留旧构造参数兼容，执行器由上下文统一提供。"""
        self._ctx: ZContext = ctx
        self._lock: RLock = RLock()
        self.source: str | None = None
        self.op_id: str | None = None
        self.run_type: RunType | None = None
        self.app: str | None = None
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.terminal_state: RunState | None = None
        self.last_status: str | None = None
        self.failed_node: str | None = None
        self.future: Future[OperationResult] | None = None
        self._run_future: Future[ApplicationRunResult] | None = None
        self.current_op: Operation | None = None

    def is_running(self) -> bool:
        """适配结果固化后才允许下一次后端请求。"""
        with self._lock:
            return self.future is not None and not self.future.done()

    def has_history(self) -> bool:
        """是否已有成功获准的运行。"""
        with self._lock:
            return self.started_at is not None

    def _start(
        self, source: str,
        op_factory: Callable[[ZContext], Operation] | None = None,
        app_id: str | None = None, instance_idx: int | None = None,
        group_id: str | None = None, display_name: str | None = None,
        refresh_config: Callable[[], None] | None = None,
    ) -> tuple[bool, Future[OperationResult] | None]:
        """同步申请全局运行权；拒绝请求不会刷新配置或覆盖旧状态。"""
        if (op_factory is None) == (app_id is None):
            raise ValueError('op_factory 与 app_id 必须二选一')

        def prepare() -> int:
            if refresh_config is not None:
                refresh_config()
            return self._ctx.current_instance_idx

        def create_operation() -> Operation:
            operation = op_factory(self._ctx)
            with self._lock:
                self.current_op = operation
                self.op_id = display_name or operation.__class__.__name__
                self.app = operation.op_name or operation.__class__.__name__
            return operation

        run = self._ctx.run_context
        idx = instance_idx if instance_idx is not None else self._ctx.current_instance_idx
        group = group_id or DEFAULT_GROUP_ID
        with self._lock:
            if self.future is not None and not self.future.done():
                return False, None
            if app_id is not None:
                submitted = run.submit_application(
                    app_id, idx, group, prepare=prepare if refresh_config is not None else None,
                )
            else:
                submitted = run.submit_operation(create_operation, display_name or 'operation', idx, group)
            if submitted is None:
                return False, None
            self.terminal_state = None
            self.last_status = None
            self.failed_node = None
            self.finished_at = None
            self.current_op = None
            self.op_id = app_id or display_name
            self.run_type = RunType.APPLICATION if app_id is not None else RunType.OPERATION
            self.app = run.get_application_name(app_id) if app_id is not None else display_name
            self.source = source
            self.started_at = time.time()
            self._run_future = submitted
            adapted: Future[OperationResult] = Future()
            # HTTP 等待方取消等待不能提前放开运行槽；停止使用显式 stop 接口。
            adapted.set_running_or_notify_cancel()
            self.future = adapted
            submitted.add_done_callback(lambda done: self._complete(done, adapted))
            return True, adapted

    def _complete(self, submitted: Future[ApplicationRunResult], adapted: Future[OperationResult]) -> None:
        """只消费本次 Future 的结果，人工停止优先于操作返回的 success。"""
        try:
            finished = submitted.result()
            terminal = {
                RunFinishReason.COMPLETED: RunState.SUCCESS,
                RunFinishReason.STOPPED: RunState.STOPPED,
            }.get(finished.finish_reason, RunState.FAILED)
            result = finished.operation_result
            if result is None or terminal != RunState.SUCCESS:
                result = OperationResult(
                    False, finished.status or ('人工结束' if terminal == RunState.STOPPED else '任务未能完成'),
                    result.data if result is not None else None,
                )
        except CancelledError:
            result, terminal = OperationResult(False, '任务在启动前被取消'), RunState.STOPPED
        except Exception as error:
            log.error('后端运行结果收口失败', exc_info=True)
            result, terminal = OperationResult(False, f'执行异常：{error}'), RunState.FAILED
        with self._lock:
            if self._run_future is submitted:
                node = getattr(self.current_op, '_current_node', None)
                self.terminal_state = terminal
                self.last_status = result.status
                self.failed_node = (getattr(node, 'cn', None) or result.status) if terminal == RunState.FAILED else None
                self.finished_at = time.time()
                self.current_op = None
        adapted.set_result(result)

    def _query_status(self) -> RunStatusResult:
        """终态读固化结果；退出过程中保持 running，与旧协议兼容。"""
        with self._lock:
            started = self.started_at
            timestamp = datetime.fromtimestamp(started).isoformat() if started is not None else None
            if self.terminal_state is not None:
                return RunStatusResult(
                    state=self.terminal_state.value, source=self.source, app=self.app,
                    started_at=timestamp,
                    duration_seconds=self.finished_at - started if self.finished_at is not None and started is not None else None,
                    last_status=self.last_status, failed_node=self.failed_node,
                )
            if started is None:
                return RunStatusResult(state=RunState.IDLE.value, source=self.source)
            progress = self.current_op
            if progress is None and self._ctx.run_context.is_submission_active(self._run_future):
                progress = self._ctx.run_context.current_application
            node = getattr(progress, '_current_node', None)
            return RunStatusResult(
                state=RunState.RUNNING.value, source=self.source, app=self.app,
                started_at=timestamp, duration_seconds=time.time() - started,
                current_node=getattr(node, 'cn', None), retry_count=getattr(progress, 'node_retry_times', None),
            )

    def _stop(self) -> tuple[bool, str | None]:
        """停止必须匹配当前提交，已结束的后端任务不能停止后来启动的 GUI 任务。"""
        with self._lock:
            if self.future is None or self.future.done():
                return False, None
            submitted, source = self._run_future, self.source
        stopped = self._ctx.run_context.stop_submission(submitted)
        return (True, source) if stopped else (False, None)
