from __future__ import annotations

from enum import IntEnum
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QListWidgetItem, QWidget
from qfluentwidgets import (
    BodyLabel,
    ListWidget,
    MessageBoxBase,
    PushButton,
    SubtitleLabel,
)

from one_dragon.utils.i18_utils import gt
from zzz_od.gui.widgets.remielle_theme import apply_control_skin

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class PreFlightAction(IntEnum):
    """区分取消、前往配置和明确选择跳过后运行。"""

    CANCEL = 0
    CONFIGURE = 1
    CONTINUE = 2


class PreFlightCheckDialog(MessageBoxBase):

    def __init__(self, issues: list[str], parent: QWidget | None = None, *, allow_skip: bool = False) -> None:
        MessageBoxBase.__init__(self, parent)
        self.allow_skip: bool = allow_skip
        self.yesButton.setText(gt('前往配置'))
        self.cancelButton.setText(gt('取消运行'))
        self.continue_button: PushButton = PushButton('跳过未配置任务并继续', self.buttonGroup)
        self.continue_button.setVisible(allow_skip)
        self.continue_button.setEnabled(allow_skip)
        self.continue_button.clicked.connect(self._continue_run)
        self.buttonLayout.insertWidget(1, self.continue_button, 2)

        self.titleLabel = SubtitleLabel(gt('运行前检查'))
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addSpacing(8)

        introduction = BodyLabel('以下任务尚未配置，可以先配置，或跳过这些任务运行其余项目：'
                                 if allow_skip else '以下配置项未就绪，请先处理后再运行：')
        introduction.setWordWrap(True)
        self.viewLayout.addWidget(introduction)
        self.viewLayout.addSpacing(4)

        self.issue_list: ListWidget = ListWidget(self)
        self.issue_list.setWordWrap(True)
        self.issue_list.setSpacing(4)
        # 保留旧窗口的滚动访问接口，内容仅有一层列表。
        self.issue_scroll: ListWidget = self.issue_list
        self.issue_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.issue_scroll.setMinimumHeight(min(220, max(64, len(issues) * 36)))
        self.issue_scroll.setMaximumHeight(280)
        for issue in issues:
            item = QListWidgetItem(issue)
            item.setToolTip(issue)
            self.issue_list.addItem(item)
        self.issue_list.currentRowChanged.connect(lambda row: self.yesButton.setEnabled(row >= 0))
        self.issue_list.setCurrentRow(0 if issues else -1)
        self.yesButton.setEnabled(bool(issues))
        self.viewLayout.addWidget(self.issue_scroll)

        self.widget.setMinimumWidth(600 if allow_skip else 460)
        apply_control_skin(self)

    @property
    def selected_issue_index(self) -> int:
        """调用方应使用此索引打开用户选中的缺项。"""
        return self.issue_list.currentRow()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if not hasattr(self, 'issue_list'):
            return
        width = max(120, self.issue_list.viewport().width() - 28)
        metrics = self.issue_list.fontMetrics()
        for index in range(self.issue_list.count()):
            item = self.issue_list.item(index)
            height = metrics.boundingRect(0, 0, width, 0, Qt.TextFlag.TextWordWrap, item.text()).height()
            item.setSizeHint(QSize(0, max(44, height + 20)))

    def _continue_run(self) -> None:
        """只有提供了跳过选项的提示窗口才能返回继续运行。"""
        if self.allow_skip:
            self.done(PreFlightAction.CONTINUE)


def check_pre_flight(ctx: ZContext) -> list[tuple[str, str, str | None]]:
    # 整套任务只检查公共前提；模型与计划由各子任务在相同执行入口检查。
    return [(issue.message, issue.main_route, issue.sub_route)
            for issue in ctx.task_preparation.check('one_dragon', ctx.current_instance_idx, 'one_dragon')]
