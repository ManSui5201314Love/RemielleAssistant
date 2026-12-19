"""复用外观设置及配置适配器，给较复杂的设置项留出独立操作行。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon, SettingCardGroup

from one_dragon_qt.view.setting.setting_custom_interface import SettingCustomInterface
from one_dragon_qt.widgets.setting_card.switch_setting_card import SwitchSettingCard


class RemielleAppearanceInterface(SettingCustomInterface):
    """密码校验与保存仍由原设置卡处理，只调整布局。"""

    def get_content_widget(self) -> QWidget:
        content = super().get_content_widget()
        self.help_opt.contentLabel.setWordWrap(True)
        self.help_opt.vBoxLayout.setAlignment(self.help_opt.contentLabel, Qt.AlignmentFlag.AlignVCenter)
        return content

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
            # 说明占满文字列，避免左对齐布局压窄后换行却没有足够高度。
            card.vBoxLayout.setAlignment(card.contentLabel, Qt.AlignmentFlag.AlignVCenter)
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

    def _add_theme_cards(self, group: SettingCardGroup) -> None:
        super()._add_theme_cards(group)
        self.gradient_opt = SwitchSettingCard(
            icon=FluentIcon.PALETTE, title='动态渐变',
            content='首页与页头缓慢变色，跟随系统减少动画设置。',
        )
        group.addSettingCard(self.gradient_opt)
        self.gradient_opt.value_changed.connect(self._change_gradient)

    def on_interface_shown(self) -> None:
        super().on_interface_shown()
        self.gradient_opt.setValue(self.ctx.custom_config.dynamic_gradient is True, emit_signal=False)

    def _change_gradient(self, enabled: bool) -> None:
        config = self.ctx.custom_config
        previous = config.dynamic_gradient
        try:
            config.dynamic_gradient = enabled
        except OSError:
            config.update('dynamic_gradient', previous, save=False)
            self.gradient_opt.setValue(previous, emit_signal=False)
            self.show_info_bar('动态渐变未保存', '请检查设置目录的写入权限和剩余空间。')
            return
        background = getattr(self.window(), 'background', None)
        if background is not None:
            background.set_motion_enabled(enabled)
