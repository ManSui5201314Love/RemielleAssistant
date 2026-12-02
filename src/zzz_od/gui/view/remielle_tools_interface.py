"""把原有辅助入口集中到工具箱，避免主导航重复堆叠。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    IconWidget,
    PushButton,
    ScrollArea,
    SubtitleLabel,
    SwitchButton,
    TitleLabel,
)

from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    RemielleIconBadge,
    apply_entry_skin,
)

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class ToolEntryButton(PushButton):
    """整张卡片承载入口，鼠标与键盘都可以打开原页面。"""

    def __init__(self, name: str, description: str, icon: FluentIcon,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setMinimumHeight(88)
        self.setAccessibleName(name)
        self.setToolTip(description)
        apply_entry_skin(self)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 14, 16, 14)
        row.setSpacing(14)
        picture = RemielleIconBadge(icon, self)
        text = QWidget(self)
        column = QVBoxLayout(text)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addWidget(BodyLabel(name, text))
        caption = CaptionLabel(description, text)
        caption.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        caption.setWordWrap(True)
        column.addWidget(caption)
        arrow = IconWidget(FluentIcon.CHEVRON_RIGHT, self)
        arrow.setFixedSize(12, 12)
        for widget, stretch in ((picture, 0), (text, 1), (arrow, 0)):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(widget, stretch)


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
        self.buttons: dict[str, ToolEntryButton] = {}
        self._grids: list[QGridLayout] = []
        self._columns: int = 0
        icons = {
            'game_assistant_interface': FluentIcon.GAME,
            'standalone_interface': FluentIcon.APPLICATION,
            'zzz_charge_plan_interface': FluentIcon.CALENDAR,
            'predefined_team_interface': FluentIcon.PEOPLE,
            'mouse_sensitivity_checker_interface': FluentIcon.MOVE,
            'plugin_interface': FluentIcon.APPLICATION,
            'resource_manager_interface': FluentIcon.DOWNLOAD,
            'app_accounts_interface': FluentIcon.PEOPLE,
            'home_interface': FluentIcon.PHOTO,
            'like_interface': FluentIcon.INFO,
            'app_devtools_interface': FluentIcon.DEVELOPER_TOOLS,
        }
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
                        ('关于与鸣谢', '项目说明、帮助与原始作者署名', 'like_interface'),
                        ('开发工具', '仅开发者模式显示', 'app_devtools_interface')]),
        ]
        for heading, entries in groups:
            layout.addWidget(SubtitleLabel(heading, content))
            grid = QGridLayout()
            grid.setSpacing(12)
            for index, (name, detail, route) in enumerate(entries):
                button = ToolEntryButton(name, detail, icons[route], content)
                button.clicked.connect(lambda _checked=False, target=route: self.open_route(target))
                grid.addWidget(button, index // 2, index % 2)
                self.buttons[route] = button
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            self._grids.append(grid)
            layout.addLayout(grid)
        pip = RemielleCard(content)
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
        self.buttons['app_devtools_interface'].setVisible(self.ctx.env_config.developer_mode)
        button = getattr(self.window(), 'pip_btn', None)
        self.pip_switch.blockSignals(True)
        self.pip_switch.setChecked(bool(button and button.active))
        self.pip_switch.blockSignals(False)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        columns = 2 if self.width() >= 720 else 1
        if columns == self._columns:
            return
        self._columns = columns
        for grid in self._grids:
            buttons = [grid.itemAt(index).widget() for index in range(grid.count())]
            for button in buttons:
                grid.removeWidget(button)
            for index, button in enumerate(buttons):
                grid.addWidget(button, index // columns, index % columns)
            grid.setColumnStretch(1, 1 if columns == 2 else 0)
