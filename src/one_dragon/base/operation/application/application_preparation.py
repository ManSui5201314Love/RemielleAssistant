"""可供 UI、调度与执行入口共用的配置缺项。"""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ApplicationIssue:
    code: str
    message: str
    app_id: str
    main_route: str = 'tasks_interface'
    sub_route: str | None = None
