"""可供 UI、调度与执行入口共用的配置缺项。"""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ApplicationIssue:
    code: str
    message: str
    app_id: str
    main_route: str = 'tasks_interface'
    sub_route: str | None = None

    @property
    def can_skip_task(self) -> bool:
        """明确的配置缺项可跳过；账号错位、读取异常和未知错误仍需上报。"""
        return self.code in {
            'missing_plan', 'missing_model', 'missing_battle',
            'missing_team', 'missing_profile', 'invalid_plan', 'missing_selection',
        }
