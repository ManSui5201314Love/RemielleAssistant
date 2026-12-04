from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPixmap,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (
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
    SearchLineEdit,
    qconfig,
    setCustomStyleSheet,
)

from one_dragon.utils.os_utils import get_resource_path
from zzz_od.branding import APP_VERSION
from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    skin_palette,
    tone_colors,
)

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


NAVIGATION_WIDTH = 224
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
        title.setTextColor(LIGHT_PALETTE.text, DARK_PALETTE.text)
        name.addWidget(title)
        self.version_label: CaptionLabel = CaptionLabel(f'REMIELLE  ·  {APP_VERSION}', self)
        self.version_label.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        name.addWidget(self.version_label)
        brand.addLayout(name, 1)
        layout.addLayout(brand)
        layout.addSpacing(8)
        layout.addWidget(CaptionLabel('当前账号 · 配置与记录分别保存', self))
        self.account_button: PushButton = PushButton(text='正在读取账号', parent=self, icon=FluentIcon.PEOPLE)
        self.account_button.setToolTip('管理当前账号与账号切换')
        self.account_button.setMinimumHeight(38)
        layout.addWidget(self.account_button)
        self.search: SearchLineEdit = SearchLineEdit(self)
        self.search.setPlaceholderText('搜索功能入口')
        layout.addWidget(self.search)
        layout.addSpacing(4)
        layout.addWidget(CaptionLabel('我的小助手', self))
        self.empty_label: CaptionLabel = CaptionLabel('没有匹配的任务入口', self)
        self.empty_label.hide()
        layout.addWidget(self.empty_label)
        self.setCompacted(False)

    def setCompacted(self, isCompacted: bool) -> None:
        self.isCompacted = False
        self.setFixedSize(ROW_WIDTH, 230)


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
        self._labels: dict[str, str] = {}
        self._positions: dict[str, NavigationItemPosition] = {}
        self._search_visibility: dict[str, bool] = {}
        self._query: str = ''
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
        self.header.account_button.clicked.connect(self._open_accounts)
        self.refresh_account()

    def paintEvent(self, event: QPaintEvent) -> None:
        palette = skin_palette()
        painter = QPainter(self)
        fill = QLinearGradient(0, 0, self.width() * 0.7, self.height())
        fill.setColorAt(0, QColor(palette.panel_bottom))
        fill.setColorAt(0.55, QColor(palette.canvas))
        fill.setColorAt(1, QColor(palette.canvas))
        painter.fillRect(self.rect(), fill)
        painter.setPen(QColor(palette.edge))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

    def refresh_account(self) -> None:
        instance = self.ctx.one_dragon_config.current_active_instance
        name = instance.name if instance is not None else '尚未选择账号'
        metrics = self.header.account_button.fontMetrics()
        self.header.account_button.setText(metrics.elidedText(name, Qt.TextElideMode.ElideRight, 155))
        self.header.account_button.setToolTip(f'{name}\n点击管理账号')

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
        self._labels[routeKey] = text
        self._positions[routeKey] = mapped
        if self._query:
            self._search_visibility[routeKey] = not item.isHidden()
            self._filter_items(self._query)
        return item

    def removeWidget(self, routeKey: str) -> None:
        super().removeWidget(routeKey)
        self._labels.pop(routeKey, None)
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

    def _filter_items(self, query: str) -> None:
        normalized = query.strip().casefold()
        if normalized and not self._query:
            self._search_visibility = {key: not self.widget(key).isHidden() for key in self._labels}
        self._query = normalized
        matches = 0
        for key, text in self._labels.items():
            item = self.widget(key)
            if item is None:
                continue
            if self._positions[key] == NavigationItemPosition.BOTTOM:
                continue
            was_visible = self._search_visibility.get(key, not item.isHidden())
            visible = was_visible and (not normalized or normalized in text.casefold())
            item.setVisible(visible)
            matches += int(visible)
        self.header.empty_label.setVisible(bool(normalized) and matches == 0)
        if not normalized:
            self._search_visibility.clear()
