"""在本次运行所在的执行上下文中选择任务和临时配置，不改写默认组。"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING

from one_dragon.base.operation.application.application_const import (
    DEFAULT_GROUP_ID,
    ONE_DRAGON_APP_ID,
)
from one_dragon.base.operation.application.application_group_config import (
    ApplicationGroupConfigItem,
)

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_config import (
        ApplicationConfig,
    )
    from one_dragon.base.operation.application.application_group_config import (
        ApplicationGroupConfig,
    )
    from one_dragon.base.operation.one_dragon_context import OneDragonContext


@dataclass(frozen=True, slots=True)
class ApplicationSelection:
    """确认时冻结顺序和账号，临时配置只供本次执行更新进度。"""

    account: int
    app_ids: tuple[str, ...]
    configs: tuple[tuple[str, ApplicationConfig], ...] = ()
    skipped: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if (type(self.account) is not int or self.account < 1 or not isinstance(self.app_ids, tuple)
                or not 1 <= len(self.app_ids) <= 60 or any(not isinstance(key, str) or not key.strip()
                or key == ONE_DRAGON_APP_ID or key.startswith('group_') for key in self.app_ids)
                or len(set(self.app_ids)) != len(self.app_ids)):
            raise ValueError('清单必须是当前账号的单项任务，不能留空、重复或嵌套任务组')
        if (not isinstance(self.configs, tuple) or any(key not in self.app_ids or config is None for key, config in self.configs)
                or len(dict(self.configs)) != len(self.configs)):
            raise ValueError('临时配置与本次清单不匹配')
        if (not isinstance(self.skipped, tuple) or len(self.skipped) >= len(self.app_ids)
                or any(key not in self.app_ids or not isinstance(reason, str) or not reason for key, reason in self.skipped)
                or len(dict(self.skipped)) != len(self.skipped)):
            raise ValueError('清单里的跳过项无效或没有剩余任务')


_current: ContextVar[tuple[object, ApplicationSelection] | None] = ContextVar('application_selection', default=None)


@contextmanager
def selection_scope(ctx: OneDragonContext, selection: ApplicationSelection) -> Iterator[None]:
    """检查和执行各有自己的作用期。取消、异常和正常返回都释放临时配置。"""
    token = _current.set((ctx, selection))
    try:
        yield
    finally:
        _current.reset(token)


def active_selection(ctx: OneDragonContext) -> ApplicationSelection | None:
    active = _current.get()
    return active[1] if active is not None and active[0] is ctx else None


def selected_config(ctx: OneDragonContext, app_id: str, account: int, group_id: str) -> ApplicationConfig | None:
    selection = active_selection(ctx)
    if selection and account == selection.account and group_id == DEFAULT_GROUP_ID:
        return next((value for key, value in selection.configs if key == app_id), None)
    return None


def group_for_run(ctx: OneDragonContext, instance_idx: int, group_id: str) -> ApplicationGroupConfig | None:
    selection = active_selection(ctx)
    if selection is not None and (selection.account != instance_idx or group_id != DEFAULT_GROUP_ID):
        raise ValueError('账号或任务组已经改变，本次清单已取消')
    group = ctx.app_group_manager.get_group_config(instance_idx=instance_idx, group_id=group_id)
    if selection is None or group is None:
        return group
    if set(selection.app_ids) - {item.app_id for item in group.app_list}:
        raise ValueError('清单中的任务已不可用，请重新安排')
    view = copy(group)
    view.app_list = [ApplicationGroupConfigItem(key, True) for key in selection.app_ids]
    return view
