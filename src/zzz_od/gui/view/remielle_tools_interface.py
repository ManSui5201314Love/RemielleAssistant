"""把原有辅助入口集中到工具箱，避免主导航重复堆叠。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    FluentIcon,
    PushButton,
    ScrollArea,
    SimpleCardWidget,
    SubtitleLabel,
    SwitchButton,
    TitleLabel,
)

from one_dragon_qt.widgets.base_interface import BaseInterface

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class RemielleToolsInterface(BaseInterface):
    """工具只负责导航，原页面和数据继续复用。"""

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        super().__init__('tools_interface', '工具箱', FluentIcon.DEVELOPER_TOOLS, parent)
        self.ctx: ZContext = ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = ScrollArea(self)
        scroll.enableTransparentBackground()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName('remielleToolsContent')
        content.setStyleSheet('#remielleToolsContent { background: transparent; }')
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 18, 20, 24)
        layout.setSpacing(16)
        layout.addWidget(TitleLabel('工具箱', content))
        layout.addWidget(BodyLabel('游戏辅助、运行配置与资源管理。', content))
        self.buttons: dict[str, PushButton] = {}
        groups = [
            ('游戏与任务', [('游戏助手', '战斗、空洞与其他游戏辅助', 'game_assistant_interface'),
                        ('独立应用', '单独运行已注册应用', 'standalone_interface'),
                        ('体力计划', '刷本顺序与电量分配', 'zzz_charge_plan_interface'),
                        ('预设编队', '管理任务使用的队伍', 'predefined_team_interface'),
                        ('鼠标校准', '检查转向与鼠标灵敏度', 'mouse_sensitivity_checker_interface')]),
            ('管理与外观', [('插件管理', '安装、更新和管理插件', 'plugin_interface'),
                        ('资源管理', '模型、模板与资源下载', 'resource_manager_interface'),
                        ('账号管理', '账号切换与多账号配置', 'app_accounts_interface'),
                        ('壁纸模式', '保留已有壁纸与背景配置', 'home_interface'),
                        ('支持上游', '原项目说明与支持入口', 'like_interface'),
                        ('开发工具', '仅开发者模式显示', 'app_devtools_interface')]),
        ]
        for heading, entries in groups:
            layout.addWidget(SubtitleLabel(heading, content))
            grid = QGridLayout()
            grid.setSpacing(12)
            for index, (name, detail, route) in enumerate(entries):
                card = SimpleCardWidget(content)
                row = QVBoxLayout(card)
                row.setContentsMargins(16, 12, 16, 12)
                button = PushButton(name, card)
                button.clicked.connect(lambda _checked=False, target=route: self.open_route(target))
                caption = BodyLabel(detail, card)
                caption.setWordWrap(True)
                row.addWidget(button)
                row.addWidget(caption)
                grid.addWidget(card, index // 2, index % 2)
                self.buttons[route] = button
            layout.addLayout(grid)
        pip = SimpleCardWidget(content)
        pip_row = QHBoxLayout(pip)
        pip_row.setContentsMargins(16, 12, 16, 12)
        pip_row.addWidget(BodyLabel('游戏退到后台时显示画中画', pip), 1)
        self.pip_switch: SwitchButton = SwitchButton('画中画', pip)
        self.pip_switch.checkedChanged.connect(self._toggle_pip)
        pip_row.addWidget(self.pip_switch)
        layout.addWidget(pip)
        layout.addStretch(1)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        outer.addWidget(scroll)

    def open_route(self, route: str) -> None:
        window = self.window()
        for index in range(window.stackedWidget.count()):
            page = window.stackedWidget.widget(index)
            if page.objectName() == route:
                window.switchTo(page)
                return
        self.show_info_bar('入口暂不可用', '请等待初始化完成后重试。')

    def _toggle_pip(self, checked: bool) -> None:
        button = getattr(self.window(), 'pip_btn', None)
        if button is not None and button.active != checked:
            button.on_click()

    def on_interface_shown(self) -> None:
        self.buttons['app_devtools_interface'].parentWidget().setVisible(self.ctx.env_config.developer_mode)
        button = getattr(self.window(), 'pip_btn', None)
        self.pip_switch.blockSignals(True)
        self.pip_switch.setChecked(bool(button and button.active))
        self.pip_switch.blockSignals(False)
