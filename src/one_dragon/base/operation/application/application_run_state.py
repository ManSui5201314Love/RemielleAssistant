"""执行结果与进程内运行权状态，不依赖界面层。"""

from __future__ import annotations

from collections.abc import Iterable
from concurrent.futures import Future
from dataclasses import dataclass, field
from enum import StrEnum
from uuid import uuid4

from one_dragon.base.operation.operation_base import OperationResult


class RunFinishReason(StrEnum):
    """最终结束原因。"""

    COMPLETED = 'COMPLETED'
    STOPPED = 'STOPPED'
    FAILED = 'FAILED'
    NOT_STARTED = 'NOT_STARTED'


class RunPhase(StrEnum):
    """展示阶段；执行循环仍沿用 STOP / RUNNING / PAUSE。"""

    IDLE = 'IDLE'
    PREPARING = 'PREPARING'
    RUNNING = 'RUNNING'
    PAUSED = 'PAUSED'
    STOPPING = 'STOPPING'
    FINALIZING = 'FINALIZING'


@dataclass(frozen=True, slots=True)
class TaskOutcome:
    """本次执行中一个子任务的最终快照，不持有上下文、配置或截图。"""

    app_id: str
    instance_idx: int
    group_id: str
    state: str
    status: str


def summarize_outcome(state: str, task_states: Iterable[str], *, nested_skips: bool = False) -> str:
    """保留原始结束原因，单独判断用户交给程序的任务实际做了多少。"""
    if state != 'completed':
        return state
    states = set(task_states)
    if states - {'succeeded', 'disabled', 'skipped', 'blocked'}:
        return 'failed'
    if states and 'succeeded' not in states:
        return 'skipped'
    if nested_skips or states & {'skipped', 'blocked'}:
        return 'partial'
    return 'completed'


@dataclass(slots=True)
class ApplicationRunResult:
    """某次运行的独立结果，后续运行不会替换其执行结果。"""

    finish_reason: RunFinishReason
    app_id: str
    instance_idx: int | None
    group_id: str | None
    status: str = ''
    report_id: str | None = None
    run_id: str = ''
    operation_result: OperationResult | None = None
    task_results: tuple[TaskOutcome, ...] = ()

    @property
    def outcome(self) -> str:
        """供计划、对话和界面共用，执行结束本身不能证明业务成功。"""
        operation = self.operation_result
        data = operation.data if operation is not None and isinstance(operation.data, dict) else {}
        if self.finish_reason == RunFinishReason.NOT_STARTED and data.get('configuration_skipped') is True:
            return 'skipped'
        if self.finish_reason == RunFinishReason.COMPLETED and (operation is None or operation.success is not True):
            return 'failed'
        return summarize_outcome(
            self.finish_reason.value.lower(), (item.state for item in self.task_results),
            nested_skips=bool(data.get('skipped_apps') or data.get('skipped_instances')),
        )


@dataclass(frozen=True, slots=True)
class RunMonitorFrame:
    """运行页一次读取的轮次、控制状态、子任务与最终结果。"""

    run_id: str | None
    current_app_id: str | None
    run_status_text: str
    is_busy: bool
    is_context_running: bool
    is_context_pause: bool
    is_context_stop: bool
    tasks: tuple[TaskOutcome, ...]
    last_run_result: ApplicationRunResult | None


@dataclass(slots=True)
class ExecutionSession:
    """一次已取得运行权的根请求，组内子任务不能改变其身份。"""

    app_id: str
    instance_idx: int
    group_id: str
    run_id: str = field(default_factory=lambda: uuid4().hex)
    thread_id: int | None = None
    finalizing: bool = False
    future: Future[ApplicationRunResult] | None = None
