"""复用外观设置及配置适配器，给较复杂的设置项留出独立操作行。"""

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout
from qfluentwidgets import SettingCardGroup

from one_dragon_qt.view.setting.setting_custom_interface import SettingCustomInterface


class RemielleAppearanceInterface(SettingCustomInterface):
    """密码校验与保存仍由原设置卡处理，只调整布局。"""

    def _init_basic_group(self) -> SettingCardGroup:
        group = super()._init_basic_group()
        for card in (self.theme_color_mode_opt, self.custom_banner_opt):
            layout = card.hBoxLayout
            # 先移出已有控件和布局；继续使用原实例，保留信号与适配器。
            while layout.count():
                layout.takeAt(0)
            layout.setContentsMargins(16, 12, 16, 12)
            top = QHBoxLayout()
            top.setSpacing(12)
            top.addWidget(card.iconLabel)
            top.addLayout(card.vBoxLayout, 1)
            top.addWidget(card.btn)
            card.contentLabel.setWordWrap(True)
            bottom = QHBoxLayout()
            bottom.setSpacing(12)
            card.password.setMinimumWidth(100)
            bottom.addLayout(card.password_layout, 1)
            bottom.addWidget(card.extra_btn)
            column = QVBoxLayout()
            column.setSpacing(10)
            column.addLayout(top)
            column.addLayout(bottom)
            layout.addLayout(column)
            card.setFixedHeight(116)
        return group
