from __future__ import annotations

from enum import IntEnum
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    MessageBoxBase,
    PushButton,
    ScrollArea,
    SubtitleLabel,
)

from one_dragon.utils.i18_utils import gt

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

        self.issue_scroll: ScrollArea = ScrollArea(self)
        self.issue_scroll.setWidgetResizable(True)
        self.issue_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.issue_scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        self.issue_scroll.setMinimumHeight(min(220, max(64, len(issues) * 36)))
        self.issue_scroll.setMaximumHeight(280)
        content = QWidget()
        content.setStyleSheet('background: transparent;')
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(10)
        for issue in issues:
            item = BodyLabel(f'{issue}')
            item.setTextFormat(Qt.TextFormat.PlainText)
            item.setWordWrap(True)
            layout.addWidget(item)
        layout.addStretch(1)
        self.issue_scroll.setWidget(content)
        self.viewLayout.addWidget(self.issue_scroll)

        self.widget.setMinimumWidth(600 if allow_skip else 460)

    def _continue_run(self) -> None:
        """只有提供了跳过选项的提示窗口才能返回继续运行。"""
        if self.allow_skip:
            self.done(PreFlightAction.CONTINUE)


def check_pre_flight(ctx: ZContext) -> list[tuple[str, str, str | None]]:
    # 整套任务只检查公共前提；模型与计划由各子任务在相同执行入口检查。
    return [(issue.message, issue.main_route, issue.sub_route)
            for issue in ctx.task_preparation.check('one_dragon', ctx.current_instance_idx, 'one_dragon')]
