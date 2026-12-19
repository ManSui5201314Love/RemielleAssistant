from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    FluentIconBase,
    NavigationBarPushButton,
    NavigationInterface,
    NavigationItemPosition,
    NavigationTreeWidget,
    NavigationWidget,
    PushButton,
    RoundMenu,
    SearchLineEdit,
    TransparentToolButton,
    qconfig,
    setCustomStyleSheet,
)

from one_dragon.utils.os_utils import get_resource_path
from zzz_od.branding import APP_VERSION
from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    apply_control_skin,
    skin_palette,
    tone_colors,
)

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext
    from zzz_od.gui.services.miyoushe_controller import MiyousheController


NAVIGATION_WIDTH = 232
ROW_WIDTH = NAVIGATION_WIDTH - 10


class RemielleNavigationHeader(NavigationWidget):
    """固定顶部的当前账号和入口搜索。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(isSelectable=False, parent=parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 18, 12, 12)
        layout.setSpacing(10)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        picture = QLabel(self)
        picture.setPixmap(QPixmap(get_resource_path('assets', 'ui', 'remielle', 'app-icon.png')).scaled(
            34, 34, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        picture.setFixedSize(34, 34)
        brand.addWidget(picture)
        name = QVBoxLayout()
        name.setSpacing(2)
        title = BodyLabel('蕾米埃尔小助手', self)
        font = title.font()
        font.setWeight(font.Weight.DemiBold)
        title.setFont(font)
        title.setTextColor(LIGHT_PALETTE.text, DARK_PALETTE.text)
        name.addWidget(title)
        self.version_label: CaptionLabel = CaptionLabel(f'版本 {APP_VERSION}', self)
        self.version_label.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        name.addWidget(self.version_label)
        brand.addLayout(name, 1)
        layout.addLayout(brand)
        self.account_button: PushButton = PushButton(text='正在读取账号', parent=self, icon=FluentIcon.PEOPLE)
        self.account_button.setToolTip('管理当前账号与账号切换')
        self.account_button.setMinimumHeight(38)
        layout.addWidget(self.account_button)
        self.search: SearchLineEdit = SearchLineEdit(self)
        self.search.setPlaceholderText('搜索   Ctrl+K')
        self.search.setAccessibleName('搜索功能入口')
        self.search.setToolTip('搜索功能入口（Ctrl+K）')
        layout.addWidget(self.search)
        self.empty_label: CaptionLabel = CaptionLabel('没有匹配的任务入口', self)
        self.empty_label.hide()
        layout.addWidget(self.empty_label)
        self.setCompacted(False)
        apply_control_skin(self)

    def setCompacted(self, isCompacted: bool) -> None:
        self.isCompacted = False
        self.setFixedSize(ROW_WIDTH, 202 if not self.empty_label.isHidden() else 178)


class RemielleNavigationAction(NavigationWidget):
    """保留旧按钮本体及其状态，将其放入展开导航的一行中。"""

    def __init__(self, original: NavigationBarPushButton, parent: QWidget | None = None) -> None:
        super().__init__(isSelectable=False, parent=parent)
        self.original: NavigationBarPushButton = original
        self.row_height: int = max(40, original.height() + 4)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 10, 2)
        layout.setSpacing(4)
        original.setParent(self)
        if original.objectName() == 'back_nav_btn':
            original.setFixedWidth(36)
            original.setSelectedColor(LIGHT_PALETTE.rose, '#973664')
            layout.setContentsMargins(14, 2, 10, 2)
            layout.setSpacing(8)
        layout.addWidget(original)
        title = '返回上级页面' if original.objectName() == 'back_nav_btn' else '画中画模式'
        self.label: BodyLabel = BodyLabel(title, self)
        layout.addWidget(self.label, 1)
        original.clicked.connect(self.clicked.emit)
        self.setCompacted(False)

    def setCompacted(self, isCompacted: bool) -> None:
        self.isCompacted = False
        self.setFixedSize(ROW_WIDTH, self.row_height)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        # 原按钮会发出 clicked；忽略它向父行传播的释放事件，避免开关被触发两次。
        if self.original.geometry().contains(event.position().toPoint()):
            event.accept()
            return
        super().mouseReleaseEvent(event)


class RemielleNavigationInterface(NavigationInterface):
    """复用 Fluent 导航面板，适配原主窗口的导航与自定义按钮接口。"""

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        super().__init__(parent=parent, showMenuButton=False, showReturnButton=False, collapsible=False)
        self.ctx: ZContext = ctx
        self.miyoushe: MiyousheController | None = None
        self._labels: dict[str, str] = {}
        self._positions: dict[str, NavigationItemPosition] = {}
        self._search_visibility: dict[str, bool] = {}
        self._query: str = ''
        self._matches: list[str] = []
        self._sources: dict[str, tuple[Callable[[str], bool], Callable[[str], None]]] = {}
        self.menu_button: TransparentToolButton | None = None
        self._navigation_menu: RoundMenu | None = None
        self._shortcuts: list[QShortcut] = []
        self.setExpandWidth(NAVIGATION_WIDTH)
        self.expand(useAni=False)
        self.setFixedWidth(NAVIGATION_WIDTH)
        self.setAcrylicEnabled(False)
        # 原导航开启透明窗口属性，产品侧栏改由自身绘制并正常擦除背景。
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)
        qconfig.themeChangedFinished.connect(self.update)
        panel_style = 'NavigationPanel { background: transparent; border: none; }'
        setCustomStyleSheet(self.panel, panel_style, panel_style)
        self.header: RemielleNavigationHeader = RemielleNavigationHeader(self)
        super().insertWidget(0, 'remielle_header', self.header, position=NavigationItemPosition.TOP)
        self.header.search.textChanged.connect(self._filter_items)
        self.header.search.returnPressed.connect(self._activate_match)
        self.header.search.searchButton.clicked.connect(self._activate_match)
        self.header.account_button.clicked.connect(self._open_accounts)
        self.refresh_account()

    def paintEvent(self, event: QPaintEvent) -> None:
        palette = skin_palette()
        painter = QPainter(self)
        paper = QLinearGradient(0, 0, 0, self.height())
        paper.setColorAt(0, QColor(palette.hero_top))
        paper.setColorAt(.5, QColor(palette.panel_top))
        paper.setColorAt(1, QColor(palette.panel_bottom))
        painter.fillRect(self.rect(), paper)
        painter.setPen(QColor(palette.edge))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

    def attach_titlebar(self, title_bar: QWidget) -> None:
        """导航菜单留在标题栏，收起侧栏后仍能进入所有可用页面。"""
        if self.menu_button is not None:
            return
        self.menu_button = TransparentToolButton(FluentIcon.MENU, title_bar)
        self.menu_button.setFixedSize(32, 28)
        self.menu_button.setAccessibleName('导航与侧栏')
        self.menu_button.setToolTip('导航与侧栏\nCtrl+Shift+B 收起或展开 · Ctrl+K 搜索')
        self.menu_button.clicked.connect(self._show_navigation_menu)
        title_bar.hBoxLayout.insertWidget(0, self.menu_button)
        self._sync_titlebar()
        for keys, callback in [('Ctrl+Shift+B', self.toggle_sidebar), ('Ctrl+K', self.show_and_focus_search)]:
            shortcut = QShortcut(QKeySequence(keys), self.window())
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

    def toggle_sidebar(self) -> None:
        self.setVisible(self.isHidden())
        self._sync_titlebar()

    def show_and_focus_search(self) -> None:
        self.show()
        self._sync_titlebar()
        self.header.search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.header.search.selectAll()

    def _sync_titlebar(self) -> None:
        title_bar = getattr(self.window(), 'titleBar', None)
        if title_bar is not None:
            # 展开侧栏时已有品牌和版本，保留系统窗口标题供任务栏和读屏使用。
            for name in ('titleLabel', 'iconLabel'):
                label = getattr(title_bar, name, None)
                if label is not None:
                    label.setVisible(self.isHidden())
            offset = 0 if self.isHidden() else self.width()
            title_bar.setGeometry(offset, 0, self.window().width() - offset, 32)

    def _show_navigation_menu(self) -> None:
        if self._navigation_menu is not None:
            self._navigation_menu.deleteLater()
        menu = RoundMenu(parent=self.menu_button)
        self._navigation_menu = menu
        action = Action('显示侧栏' if self.isHidden() else '隐藏侧栏', menu)
        action.triggered.connect(self.toggle_sidebar)
        menu.addAction(action)
        search = Action('搜索功能入口', menu)
        search.triggered.connect(self.show_and_focus_search)
        menu.addAction(search)
        menu.addSeparator()
        for key, text in self._labels.items():
            item = self.widget(key)
            # 搜索结果不改变导航菜单；原本隐藏的开发或辅助入口继续隐藏。
            available = self._search_visibility.get(key, not item.isHidden())
            if not available:
                continue
            route = Action(text, menu)
            route.triggered.connect(lambda checked=False, target=item: target.itemWidget.itemClicked.emit(True, False))
            menu.addAction(route)
        menu.exec(self.menu_button.mapToGlobal(QPoint(0, self.menu_button.height())))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if isinstance(watched, NavigationTreeWidget):
            if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
                watched.itemWidget.update()
            elif event.type() == QEvent.Type.KeyPress and event.key() in (
                    Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                if not event.isAutoRepeat() and watched.isEnabled():
                    watched.itemWidget.itemClicked.emit(True, False)
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def _style_item(self, item: NavigationTreeWidget) -> None:
        """只绘制叶子行，继续由原树控件处理选择、展开与路由。"""
        original = item.itemWidget.paintEvent
        font = item.font()
        font.setPointSizeF(10.5)
        item.setFont(font)
        item.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        item.setAccessibleName(item.text())
        item.installEventFilter(self)

        def paint(event: QPaintEvent) -> None:
            if not item.isLeaf():
                original(event)
                return
            target = item.itemWidget
            palette = skin_palette()
            painter = QPainter(target)
            painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            painter.setPen(Qt.PenStyle.NoPen)
            rect = QRectF(target.rect()).adjusted(6, 1, -6, -1)
            if item.isSelected or target.isEnter:
                painter.setBrush(QColor(palette.selected if item.isSelected else palette.hover))
                painter.drawRoundedRect(rect, 10, 10)
            if item.isSelected:
                painter.setBrush(QColor(palette.rose))
                painter.drawRoundedRect(QRectF(8, rect.center().y() - 8, 3, 16), 1.5, 1.5)
            item.icon().paint(painter, 23, (target.height() - 17) // 2, 17, 17)
            row_font = item.font()
            if item.isSelected:
                row_font.setWeight(row_font.Weight.DemiBold)
            painter.setFont(row_font)
            painter.setPen(QColor(palette.rose if item.isSelected else palette.text))
            painter.drawText(QRectF(54, 0, target.width() - 68, target.height()),
                             Qt.AlignmentFlag.AlignVCenter, item.text())
            if item.hasFocus():
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(palette.rose), 2))
                painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 7, 7)

        item.itemWidget.paintEvent = paint

    def refresh_account(self) -> None:
        instance = self.ctx.one_dragon_config.current_active_instance
        local_name = instance.name if instance is not None else ''
        name = local_name if local_name and not local_name.isdecimal() else '未知'
        if self.miyoushe is not None and self.miyoushe.account == self.ctx.current_instance_idx:
            name = (self.miyoushe.snapshot.get('selected_role') or {}).get('nickname', name)
        metrics = self.header.account_button.fontMetrics()
        self.header.account_button.setText(metrics.elidedText(name, Qt.TextElideMode.ElideRight, 155))
        self.header.account_button.setToolTip(f'{name}\n点击管理账号')

    def set_miyoushe_controller(self, controller: MiyousheController) -> None:
        """导航读取与主页相同的账号昵称，切换和解绑即时刷新。"""
        if self.miyoushe is not None:
            self.miyoushe.changed.disconnect(self.refresh_account)
        self.miyoushe = controller
        controller.changed.connect(self.refresh_account)
        self.refresh_account()

    def _open_accounts(self) -> None:
        window = self.window()
        stacked = getattr(window, 'stackedWidget', None)
        if stacked is None:
            return
        for index in range(stacked.count()):
            target = stacked.widget(index)
            if target.objectName() == 'app_accounts_interface':
                window.switchTo(target)
                return

    def addItem(
        self,
        routeKey: str,
        icon: str | QIcon | FluentIconBase,
        text: str,
        onClick: Callable | None = None,
        selectable: bool = True,
        position: NavigationItemPosition = NavigationItemPosition.TOP,
        tooltip: str | None = None,
        parentRouteKey: str | None = None,
        selectedIcon: str | QIcon | FluentIconBase | None = None,
    ) -> NavigationTreeWidget:
        """MSFluentWindow 的 selectedIcon 参数在树形导航中沿用常态图标。"""
        mapped = NavigationItemPosition.SCROLL if position == NavigationItemPosition.TOP else position
        item = super().addItem(routeKey, icon, text, onClick, selectable, mapped, tooltip, parentRouteKey)
        # 树形行默认开启顶层透明窗口属性，连带关闭背景清除。
        # 固定侧栏在搜索、隐藏入口后会重排，必须让 Qt 擦除旧文字和图标。
        item.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        item.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)
        item.setTextColor(LIGHT_PALETTE.text, DARK_PALETTE.text)
        item.setIndicatorColor(*tone_colors())
        self._style_item(item)
        item.clicked.connect(lambda _user: self._after_click(routeKey))
        self._labels[routeKey] = text
        self._positions[routeKey] = mapped
        if self._query:
            self._search_visibility[routeKey] = not item.isHidden()
            self._filter_items(self._query)
        return item

    def removeWidget(self, routeKey: str) -> None:
        super().removeWidget(routeKey)
        self._labels.pop(routeKey, None)
        self._sources.pop(routeKey, None)
        self._positions.pop(routeKey, None)
        self._search_visibility.pop(routeKey, None)
        if self._query:
            self._filter_items(self._query)

    def insertWidget(
        self,
        index: int,
        routeKey: str,
        widget: NavigationWidget,
        onClick: Callable | None = None,
        position: NavigationItemPosition = NavigationItemPosition.TOP,
        tooltip: str | None = None,
        parentRouteKey: str | None = None,
    ) -> None:
        mapped = NavigationItemPosition.SCROLL if position == NavigationItemPosition.TOP else position
        if isinstance(widget, NavigationBarPushButton):
            widget = RemielleNavigationAction(widget, self)
        super().insertWidget(index, routeKey, widget, onClick, mapped, tooltip, parentRouteKey)

    def register_search(self, key: str, matches: Callable[[str], bool], open_query: Callable[[str], None]) -> None:
        self._sources[key] = matches, open_query

    def _activate_match(self) -> None:
        if not self._query:
            return
        self._filter_items(self.header.search.text())
        if len(self._matches) == 1:
            self.widget(self._matches[0]).click()

    def _after_click(self, key: str) -> None:
        if not self._query:
            return
        query = self._query
        self.header.search.clear()
        source = self._sources.get(key)
        if source and query not in self._labels[key].casefold() and source[0](query):
            source[1](query)

    def _filter_items(self, query: str) -> None:
        normalized = query.strip().casefold()
        if normalized and not self._query:
            self._search_visibility = {key: not self.widget(key).isHidden() for key in self._labels}
        self._query = normalized
        direct: list[str] = []
        nested: list[str] = []
        for key, text in self._labels.items():
            item = self.widget(key)
            if item is None:
                continue
            was_visible = self._search_visibility.get(key, not item.isHidden())
            if normalized and was_visible:
                if normalized in text.casefold():
                    direct.append(key)
                elif key in self._sources and self._sources[key][0](normalized):
                    nested.append(key)
            if self._positions[key] != NavigationItemPosition.BOTTOM:
                item.setVisible(was_visible and (not normalized or key in direct or key in nested))
        self._matches = direct or nested
        hint = ''
        if normalized and not self._matches:
            hint = '没有匹配的入口'
        elif not direct and len(nested) == 1:
            hint = f'回车在「{self._labels[nested[0]]}」中打开'
        self.header.empty_label.setText(hint)
        self.header.empty_label.setVisible(bool(hint))
        self.header.setCompacted(False)
        if not normalized:
            self._search_visibility.clear()
