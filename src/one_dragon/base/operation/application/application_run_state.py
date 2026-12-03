"""执行结果与进程内运行权状态，不依赖界面层。"""

from __future__ import annotations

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
