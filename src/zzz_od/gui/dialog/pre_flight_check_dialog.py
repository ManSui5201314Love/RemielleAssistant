from __future__ import annotations

from PySide6.QtWidgets import QWidget
from qfluentwidgets import BodyLabel, MessageBoxBase, SubtitleLabel

from one_dragon.utils.i18_utils import gt
from zzz_od.context.zzz_context import ZContext


class PreFlightCheckDialog(MessageBoxBase):

    def __init__(self, issues: list[str], parent: QWidget | None = None):
        MessageBoxBase.__init__(self, parent)
        self.yesButton.setText(gt('前往配置'))
        self.cancelButton.setText(gt('仍然继续'))

        self.titleLabel = SubtitleLabel(gt('运行前检查'))
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addSpacing(8)

        self.viewLayout.addWidget(BodyLabel(gt('以下配置项未就绪，可能影响正常运行：')))
        self.viewLayout.addSpacing(4)

        for issue in issues:
            item = BodyLabel(f'{issue}')
            item.setWordWrap(True)
            self.viewLayout.addWidget(item)

        self.widget.setMinimumWidth(420)


def check_pre_flight(ctx: ZContext) -> list[tuple[str, str, str | None]]:
    # 整套任务只检查公共前提；模型与计划由各子任务在相同执行入口检查。
    return [(issue.message, issue.main_route, issue.sub_route)
            for issue in ctx.task_preparation.check('one_dragon', ctx.current_instance_idx, 'one_dragon')]
