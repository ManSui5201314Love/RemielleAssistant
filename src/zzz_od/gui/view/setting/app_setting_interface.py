"""分类设置页和跨分类搜索。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QKeyEvent, QKeySequence, QResizeEvent, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QListWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    ComboBox,
    FluentIcon,
    ListWidget,
    SearchLineEdit,
    SettingCard,
    TransparentPushButton,
)

from one_dragon_qt.view.setting.setting_env_interface import SettingEnvInterface
from one_dragon_qt.view.setting.setting_push_interface import SettingPushInterface
from one_dragon_qt.widgets.fast_scroll_area import FastScrollArea
from one_dragon_qt.widgets.pivot_navi_interface import PivotNavigatorInterface
from zzz_od.context.zzz_context import ZContext
from zzz_od.gui.view.setting.remielle_appearance_interface import (
    RemielleAppearanceInterface,
)
from zzz_od.gui.view.setting.setting_game_interface import SettingGameInterface
from zzz_od.gui.view.setting.settings_rows import style_rows
from zzz_od.gui.view.setting.settings_search import (
    SettingMatch,
    available,
    group_of,
    search_settings,
    settings_in,
)
from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import apply_control_skin


class AppSettingInterface(PivotNavigatorInterface):
    """搜索结果与编辑区分开，搜索过程中不改变控件可见性或用户选择。"""

    CATEGORIES = ['游戏与操控', '环境与快捷键', '通知与推送', '主题与外观']
    ICONS = [FluentIcon.GAME, FluentIcon.COMMAND_PROMPT, FluentIcon.MESSAGE, FluentIcon.PALETTE]

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        self.ctx: ZContext = ctx
        self._matches: list[SettingMatch] = []
        self._entries: list[SettingMatch] | None = None
        self._located: SettingCard | None = None
        super().__init__('app_setting_interface', '设置', FluentIcon.SETTING, parent)
        self.pivot.hide()
        self.v_box_layout.removeWidget(self.stacked_widget)
        self.v_box_layout.setContentsMargins(28, 24, 20, 16)
        self.v_box_layout.setSpacing(14)
        heading = RemiellePageHeader('设置', self)
        self.page_title = heading.title
        self.search: SearchLineEdit = SearchLineEdit(self)
        self.search.setMinimumWidth(248)
        self.search.setPlaceholderText('搜索所有设置')
        self.search.setAccessibleName('搜索所有设置')
        self.search.setToolTip('搜索所有设置  Ctrl+F')
        self.search.textChanged.connect(self._filter_settings)
        self.search.returnPressed.connect(self._activate_result)
        self.search.searchButton.clicked.connect(self._activate_result)
        self.search.installEventFilter(self)
        self.find_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
        self.find_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.find_shortcut.activated.connect(self._focus_search)
        heading.add_action(self.search)
        self.guide = TransparentPushButton(FluentIcon.HELP, '指南', self)
        self.guide.clicked.connect(self._open_guide)
        heading.add_action(self.guide)
        self.v_box_layout.addWidget(heading)

        self.picker = ComboBox(self)
        self.picker.addItems(self.CATEGORIES)
        self.picker.setAccessibleName('设置分类')
        self.picker.currentIndexChanged.connect(self._select_category)
        self.picker.hide()
        self.v_box_layout.addWidget(self.picker)
        body = QHBoxLayout()
        body.setSpacing(10)
        self.categories: ListWidget = ListWidget(self)
        self.categories.setAccessibleName('设置分类')
        self.categories.setFixedWidth(180)
        self.categories.setIconSize(QSize(18, 18))
        self.categories.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for title, icon in zip(self.CATEGORIES, self.ICONS, strict=True):
            item = QListWidgetItem(icon.qicon(), title)
            item.setSizeHint(QSize(166, 46))
            self.categories.addItem(item)
        self.categories.currentRowChanged.connect(self._select_category)
        self.categories.itemClicked.connect(self.search.clear)
        body.addWidget(self.categories)
        body.addWidget(self.stacked_widget, 1)
        results = QVBoxLayout()
        self.results_view = QWidget(self)
        self.results_view.setLayout(results)
        results.setContentsMargins(10, 10, 10, 0)
        self.empty_label = CaptionLabel('没有找到匹配的设置', self.results_view)
        self.result_count = CaptionLabel('', self.results_view)
        results.addWidget(self.empty_label)
        results.addWidget(self.result_count)
        self.results = ListWidget(self.results_view)
        self.results.setIconSize(QSize(18, 18))
        self.results.setAccessibleName('设置搜索结果')
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.itemClicked.connect(self._activate_result)
        self.results.itemActivated.connect(self._activate_result)
        self.results.installEventFilter(self)
        results.addWidget(self.results, 1)
        body.addWidget(self.results_view, 1)
        self.results_view.hide()
        self.v_box_layout.addLayout(body, 1)
        self._highlight = QTimer(self)
        self._highlight.setSingleShot(True)
        self._highlight.timeout.connect(self._clear_highlight)
        self.stacked_widget.currentChanged.connect(self._page_changed)
        self._page_changed(0)
        apply_control_skin(self)

    def create_sub_interface(self) -> None:
        for page in (SettingGameInterface(self.ctx), SettingEnvInterface(self.ctx),
                     SettingPushInterface(self.ctx), RemielleAppearanceInterface(self.ctx)):
            self.add_sub_interface(page)

    def _focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def _select_category(self, index: int) -> None:
        if index >= 0:
            self.search.clear()
            self.stacked_widget.setCurrentIndex(index)

    def _open_guide(self) -> None:
        help_card = getattr(self.stacked_widget.currentWidget(), 'help_opt', None)
        if help_card and not help_card.linkButton.isHidden():
            help_card.linkButton.click()

    def _page_changed(self, index: int) -> None:
        self._clear_highlight()
        self._entries = None
        with QSignalBlocker(self.categories), QSignalBlocker(self.picker):
            self.categories.setCurrentRow(index)
            self.picker.setCurrentIndex(index)
        page = self.stacked_widget.currentWidget()
        help_card = getattr(page, 'help_opt', None)
        self.guide.setVisible(help_card is not None and not help_card.linkButton.isHidden())
        if help_card is not None:
            help_card.hide()
        if not page.property('rowsStyled') and getattr(page, '_init', True):
            style_rows(page)
            page.setProperty('rowsStyled', True)

    def _index(self) -> list[SettingMatch]:
        return [entry for i in range(self.stacked_widget.count())
                for entry in settings_in(self.stacked_widget.widget(i), i)]

    def matches_query(self, query: str) -> bool:
        return bool(search_settings(query, self._index(), self.CATEGORIES))

    def open_query(self, query: str) -> None:
        self.search.setText(query)
        if len(self._matches) == 1:
            self._activate_result()
        else:
            self._focus_search()

    def _filter_settings(self, text: str) -> None:
        query = text.strip()
        self.results_view.setVisible(bool(query))
        self.stacked_widget.setVisible(not query)
        self._clear_highlight()
        self.results.clear()
        self._matches = []
        if not query:
            self._entries = None
            return
        if self._entries is None:
            self._entries = self._index()
        self._matches = search_settings(query, self._entries, self.CATEGORIES)
        self.empty_label.setVisible(not self._matches)
        self.result_count.setVisible(bool(self._matches))
        self.result_count.setText(f'找到 {len(self._matches)} 项设置')
        for match in self._matches:
            path = '  ›  '.join(filter(None, [self.CATEGORIES[match.page], match.group]))
            title = f'{match.title}     ·     {path}'
            item = QListWidgetItem(self.ICONS[match.page].qicon(), title)
            item.setToolTip(title)
            item.setSizeHint(QSize(0, 46))
            self.results.addItem(item)
        if self._matches:
            self.results.setCurrentRow(0)
            self.results.scrollToTop()

    def _activate_result(self) -> None:
        index = self.results.currentRow()
        if not 0 <= index < len(self._matches):
            return
        match = self._matches[index]
        self.search.clear()
        self.stacked_widget.setCurrentIndex(match.page)
        page = self.stacked_widget.currentWidget()
        card = match.card
        if card is None:
            card = next((item.card for item in settings_in(page, match.page)
                         if item.title == match.title), None)
        if card is None or not available(card, page):
            self.show_info_bar('设置暂不可用', '当前配置下没有这个选项，请重新搜索。')
            return
        group = group_of(card, page)
        if group is not None:
            group.setExpand(True)
            # 直接跳到目标位置，避免滚到仍处于折叠过程的旧坐标。
            group.expandAni.setCurrentTime(group.expandAni.duration())
        self._located = card
        card.setProperty('located', True)
        card.update()
        card.setFocus(Qt.FocusReason.ShortcutFocusReason)
        QTimer.singleShot(0, self, self._scroll_to_result)
        self._highlight.start(2200)

    def _scroll_to_result(self) -> None:
        page = self.stacked_widget.currentWidget()
        scroll = page.findChild(FastScrollArea)
        if self._located is not None and scroll is not None and available(self._located, page):
            scroll.ensureWidgetVisible(self._located, 0, 36)

    def _clear_highlight(self) -> None:
        if self._located is not None:
            self._highlight.stop()
            self._located.setProperty('located', False)
            self._located.update()
            self._located = None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            if event.key() == Qt.Key.Key_Escape and self.search.text():
                self.search.clear()
                self.search.setFocus()
                return True
            if watched is self.search and self._matches and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                delta = -1 if event.key() == Qt.Key.Key_Up else 1
                self.results.setCurrentRow((self.results.currentRow() + delta) % len(self._matches))
                return True
        return super().eventFilter(watched, event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        narrow = self.width() < 790
        self.categories.setVisible(not narrow)
        self.picker.setVisible(narrow)
        self.search.setFixedWidth(max(248, min(388, self.width() - 424)))

    def on_interface_shown(self) -> None:
        super().on_interface_shown()
        self._page_changed(self.stacked_widget.currentIndex())

    def on_interface_hidden(self) -> None:
        self.search.clear()
        self._clear_highlight()
        super().on_interface_hidden()
