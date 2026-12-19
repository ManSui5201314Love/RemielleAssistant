"""把原有辅助入口集中到工具箱，避免主导航重复堆叠。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence, QResizeEvent, QShortcut
from PySide6.QtWidgets import QBoxLayout, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    IconWidget,
    PushButton,
    ScrollArea,
    SearchLineEdit,
    SubtitleLabel,
    SwitchButton,
    setCustomStyleSheet,
)

from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.branding import APP_VERSION
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_mascot import RemielleMascot
from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    RemielleIconBadge,
    SkinTone,
    apply_control_skin,
)

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class ToolEntryButton(PushButton):
    """按钮本身保留焦点与键盘操作，图文不截走点击。"""

    def __init__(self, name: str, description: str, icon: FluentIcon, tone: SkinTone,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        self.setMinimumHeight(84)
        self.setAccessibleName(name)
        self.setToolTip(description)
        self.setAccessibleDescription(description)
        styles = [
            f'PushButton {{ border: 1px solid transparent; border-bottom-color: {palette.edge};'
            f' border-radius: 0; background: transparent; }}'
            f'PushButton:hover {{ background: {palette.hover}; border-radius: 8px; }}'
            f'PushButton:pressed {{ background: {palette.selected}; }}'
            f'PushButton:focus {{ border: 1px solid {palette.violet}; border-radius: 8px; }}'
            for palette in (LIGHT_PALETTE, DARK_PALETTE)
        ]
        setCustomStyleSheet(self, *styles)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 9, 14, 9)
        row.setSpacing(14)
        picture = RemielleIconBadge(icon, self, tone)
        picture.setFixedSize(48, 48)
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
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(14)
        header = RemiellePageHeader('工具箱', content)
        self.search = SearchLineEdit(header)
        self.search.setPlaceholderText('搜索工具')
        self.search.setAccessibleName('搜索工具')
        self.search.setMinimumWidth(215)
        self.search.setMaximumWidth(340)
        header.add_action(self.search)
        self.find_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
        self.find_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.find_shortcut.activated.connect(self.search.setFocus)
        layout.addWidget(header)
        self._assistant = assistant = RemielleCard(content, hero=True)
        banner = QHBoxLayout(assistant)
        banner.setContentsMargins(16, 12, 16, 12)
        self.mascot = RemielleMascot(assistant, size=100)
        banner.addWidget(self.mascot)
        assistant_column = QVBoxLayout()
        assistant_column.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        banner.addLayout(assistant_column, 1)
        assistant_column.setSpacing(8)
        self.update_status = BodyLabel(f'蕾米埃尔小助手 {APP_VERSION}', assistant)
        self.update_status.setTextFormat(Qt.TextFormat.PlainText)
        self.update_status.setWordWrap(True)
        assistant_column.addWidget(self.update_status)
        actions = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self._assistant_actions: QBoxLayout = actions
        self.check_update_button: PushButton = PushButton(FluentIcon.SYNC, '检查更新', assistant)
        self.check_update_button.clicked.connect(self._check_update)
        self.release_notes_button: PushButton = PushButton(FluentIcon.DOCUMENT, '蕾米埃尔的更新信', assistant)
        self.release_notes_button.clicked.connect(self._show_release_notes)
        self.desktop_pet_button: PushButton = PushButton(FluentIcon.PEOPLE, '请蕾米埃尔到桌面', assistant)
        self.desktop_pet_button.clicked.connect(self._show_desktop_pet)
        self._actions = {
            self.desktop_pet_button: '桌宠 桌面 陪伴 伙伴 蕾米埃尔',
            self.check_update_button: '检查 更新 版本 下载 升级',
            self.release_notes_button: '更新信 更新 日志 版本 说明',
        }
        for action in self._actions:
            actions.addWidget(action)
        actions.addStretch(1)
        assistant_column.addLayout(actions)
        self.desktop_pet_button.setToolTip('也可以直接把左侧的蕾米埃尔拖到桌面')
        layout.addWidget(assistant)
        self.buttons: dict[str, ToolEntryButton] = {}
        self._groups: list[tuple[SubtitleLabel, QGridLayout, list[str]]] = []
        self._keywords: dict[str, str] = {}
        self._columns: int = 0
        groups = [
            ('游戏与任务', [
                ('游戏助手', '战斗与空洞辅助', 'game_assistant_interface', FluentIcon.GAME, 'violet', '自动战斗'),
                ('独立应用', '单独运行某个任务', 'standalone_interface', FluentIcon.APPLICATION, 'aqua', '单独 启动'),
                ('体力计划', '安排刷本顺序与电量', 'zzz_charge_plan_interface', FluentIcon.CALENDAR, 'gold', '副本'),
                ('预设编队', '管理任务使用的队伍', 'predefined_team_interface', FluentIcon.PEOPLE, 'rose', '配队 阵容'),
            ]),
            ('管理与辅助', [
                ('账号管理', '切换账号与米游社扫码', 'app_accounts_interface', FluentIcon.PEOPLE, 'rose', '登录 账户'),
                ('资源管理', '下载模型与模板', 'resource_manager_interface', FluentIcon.DOWNLOAD, 'violet', '资源包'),
                ('鼠标校准', '检查转向与灵敏度', 'mouse_sensitivity_checker_interface', FluentIcon.MOVE, 'aqua', '校正'),
                ('关于与鸣谢', '项目说明与作者署名', 'like_interface', FluentIcon.INFO, 'gold', '帮助 开源'),
                ('开发工具', '调试与诊断', 'app_devtools_interface', FluentIcon.DEVELOPER_TOOLS, 'violet', '开发者'),
            ]),
        ]
        for heading, entries in groups:
            label = SubtitleLabel(heading, content)
            layout.addWidget(label)
            grid = QGridLayout()
            grid.setHorizontalSpacing(28)
            grid.setVerticalSpacing(0)
            grid.setColumnStretch(0, 1)
            routes = []
            for name, detail, route, icon, tone, aliases in entries:
                button = ToolEntryButton(name, detail, icon, tone, content)
                button.clicked.connect(lambda _checked=False, target=route: self.open_route(target))
                self.buttons[route] = button
                self._keywords[route] = f'{heading} {name} {detail} {aliases}'
                routes.append(route)
            self._groups.append((label, grid, routes))
            layout.addLayout(grid)
        self._pip = pip = QWidget(content)
        pip_row = QHBoxLayout(pip)
        pip_row.setContentsMargins(16, 12, 16, 12)
        pip_row.addWidget(BodyLabel('游戏退到后台时显示画中画', pip), 1)
        self.pip_switch: SwitchButton = SwitchButton('画中画', pip)
        self.pip_switch.checkedChanged.connect(self._toggle_pip)
        pip_row.addWidget(self.pip_switch)
        layout.addWidget(pip)
        self._empty = CaptionLabel('没有找到相关工具', content)
        layout.addWidget(self._empty)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._open_match)
        self.search.searchButton.clicked.connect(self._open_match)
        self._scroll = scroll
        layout.addStretch(1)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        apply_control_skin(content)
        self._filter()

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
            try:
                button.on_click()
            finally:
                self._sync_pip()
        else:
            self._sync_pip()

    def _sync_pip(self) -> None:
        button = getattr(self.window(), "pip_btn", None)
        with QSignalBlocker(self.pip_switch):
            self.pip_switch.setEnabled(button is not None)
            self.pip_switch.setChecked(bool(button and button.active))

    def set_update_status(self, status: str, busy: bool) -> None:
        """检查与下载期间禁止重复请求，实际错误直接显示。"""
        self.update_status.setText(status)
        self.check_update_button.setEnabled(not busy)
        self.release_notes_button.setEnabled(not busy)

    def _check_update(self) -> None:
        """复用本窗口控制器，工具页面不重复实现网络请求。"""
        controller = getattr(self.window(), 'update_controller', None)
        if controller is not None:
            controller.check(manual=True)
        else:
            self.show_info_bar('更新入口尚未准备好', '请等待主窗口初始化后重试。')

    def _show_release_notes(self) -> None:
        """即使离线，也可以重新阅读本次安装附带的更新信。"""
        controller = getattr(self.window(), 'update_controller', None)
        if controller is not None:
            controller.show_current_notes()
        else:
            self.show_info_bar('更新信尚未准备好', '请等待主窗口初始化后重试。')

    def _show_desktop_pet(self) -> None:
        """与首页拖出使用同一个管理器，避免重复创建桌宠。"""
        manager = getattr(self.window(), 'desktop_pet_manager', None)
        if manager is not None:
            manager.show_pet()
        else:
            self.show_info_bar('桌宠尚未准备好', '请等待主窗口初始化后重试。')

    def _allowed(self, route: str) -> bool:
        return route != 'app_devtools_interface' or self.ctx.env_config.developer_mode

    def matches_query(self, query: str) -> bool:
        words = query.strip().casefold().split()
        return (any(self._allowed(route) and all(word in text for word in words)
                    for route, text in self._keywords.items())
                or any(all(word in text for word in words)
                       for text in (*self._actions.values(), '画中画 后台 小窗 pip')))

    def open_query(self, query: str) -> None:
        self.search.setText(query)
        self.search.setFocus()
        self._open_match()

    def _filter(self) -> None:
        words = self.search.text().strip().casefold().split()
        columns = self._columns or 2
        self._visible_routes: list[str] = []
        for heading, grid, routes in self._groups:
            count = 0
            for route in routes:
                button = self.buttons[route]
                grid.removeWidget(button)
                visible = self._allowed(route) and all(word in self._keywords[route] for word in words)
                button.setVisible(visible)
                if visible:
                    grid.addWidget(button, count // columns, count % columns)
                    self._visible_routes.append(route)
                    count += 1
            grid.setColumnStretch(1, 1 if count and columns == 2 else 0)
            heading.setVisible(bool(count))
        for action, keywords in self._actions.items():
            action.setVisible(all(word in keywords for word in words))
        assistant = any(not action.isHidden() for action in self._actions)
        self._assistant.setVisible(assistant)
        pip = all(word in '画中画 后台 小窗 pip' for word in words)
        self._pip.setVisible(pip)
        self._empty.setVisible(not (self._visible_routes or assistant or pip))
        if self.sender() is self.search:
            self._scroll.verticalScrollBar().setValue(0)

    def _open_match(self) -> None:
        # 回车只能进入唯一匹配的页面，不能触发更新、开关和桌宠等操作。
        if (len(self._visible_routes) == 1 and self._pip.isHidden() and self._assistant.isHidden()
                and self.search.text().strip()):
            self.open_route(self._visible_routes[0])

    def on_interface_shown(self) -> None:
        self._filter()
        self._sync_pip()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._assistant_actions.setDirection(
            QBoxLayout.Direction.LeftToRight if self.width() >= 720 else QBoxLayout.Direction.TopToBottom)
        columns = 2 if self.width() >= 720 else 1
        if columns != self._columns:
            self._columns = columns
            self._filter()
