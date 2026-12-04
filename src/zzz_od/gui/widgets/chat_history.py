"""可搜索的本地会话侧栏，账号与会话切换仍由共用控制器处理。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QListWidget, QListWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, FluentIcon, LineEdit, PushButton, isDarkTheme

from zzz_od.gui.widgets.remielle_theme import skin_palette


class ChatHistory(QFrame):
    """只呈现标题与身份，不读取完整聊天或密钥。"""

    selected = Signal(str)
    new_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('chatHistory')
        self.setFixedWidth(190)
        self._conversations: list[dict[str, Any]] = []
        self._current: str = ''
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 14, 4)
        layout.setSpacing(16)
        self.new_button: PushButton = PushButton(FluentIcon.ADD, '新对话', self)
        self.new_button.setFixedHeight(38)
        layout.addWidget(self.new_button)
        self.search: LineEdit = LineEdit(self)
        self.search.setPlaceholderText('搜索对话')
        self.search.setAccessibleName('搜索本地对话')
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        layout.addWidget(CaptionLabel('最近对话', self))
        self.list: QListWidget = QListWidget(self)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setSpacing(3)
        self.list.setWordWrap(False)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.setAccessibleName('本地对话历史')
        layout.addWidget(self.list, 1)
        self.empty: CaptionLabel = CaptionLabel(self)
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty)
        layout.addWidget(CaptionLabel('对话仅保存在这台电脑', self))
        self.search.textChanged.connect(self._filter)
        self.new_button.clicked.connect(self.new_requested.emit)
        self.list.currentItemChanged.connect(self._selected)
        self.apply_theme()

    def set_conversations(self, conversations: list[dict[str, Any]], current: str) -> None:
        self._conversations = conversations
        self._current = current
        self._filter()

    def _filter(self) -> None:
        query = self.search.text().strip().casefold()
        self.list.blockSignals(True)
        self.list.clear()
        for conversation in self._conversations:
            if query and query not in conversation['title'].casefold():
                continue
            item = QListWidgetItem(conversation['title'])
            item.setData(Qt.ItemDataRole.UserRole, conversation['id'])
            item.setToolTip(conversation['title'])
            self.list.addItem(item)
            if conversation['id'] == self._current:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self.empty.setText('没有匹配的对话' if query else '从一场新对话开始吧。')
        self.empty.setVisible(self.list.count() == 0)

    def _selected(self, item: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        if item and item.data(Qt.ItemDataRole.UserRole) != self._current:
            self.selected.emit(item.data(Qt.ItemDataRole.UserRole))

    def apply_theme(self) -> None:
        dark = isDarkTheme()
        palette = skin_palette()
        text, hover, selected = palette.text, ('#30303f' if dark else '#f0edf6'), ('#393246' if dark else '#ebe4f5')
        self.setStyleSheet(f'QFrame#chatHistory {{ background: transparent; border: none; border-right: 1px solid {palette.edge}; }} '
                           f'QListWidget {{ background: transparent; color: {text}; border: none; outline: none; }} '
                           'QListWidget::item { padding: 10px 8px; border-radius: 8px; } '
                           f'QListWidget::item:hover {{ background: {hover}; }} '
                           f'QListWidget::item:selected {{ background: {selected}; color: {text}; }}')
