from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QWidget
from qfluentwidgets import FluentIcon

from one_dragon_qt.widgets.pivot_navi_interface import PivotNavigatorInterface
from zzz_od.gui.view.tasks.remielle_tasks_interface import RemielleTasksInterface

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class RemielleTasksNavigator(PivotNavigatorInterface):
    """任务工作区沿用现有设置页面栈和主窗口返回按钮。"""

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        self.ctx: ZContext = ctx
        super().__init__('tasks_interface', '任务', FluentIcon.CHECKBOX, parent)
        self.pivot.hide()

    def create_sub_interface(self) -> None:
        self.tasks_page: RemielleTasksInterface = RemielleTasksInterface(self.ctx)
        self.add_sub_interface(self.tasks_page, enable_page_stack=True)
