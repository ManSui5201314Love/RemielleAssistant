"""可搜索的本地会话侧栏，账号与会话切换仍由共用控制器处理。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import CaptionLabel, FluentIcon, LineEdit, PushButton

from zzz_od.gui.widgets.remielle_theme import skin_palette


class ChatHistory(QFrame):
    """只呈现标题与身份，不读取完整聊天或密钥。"""

    selected = Signal(str)
    new_requested = Signal()
    back_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('chatHistory')
        self.setFixedWidth(190)
        self._compact: bool = False
        self._conversations: list[dict[str, Any]] = []
        self._current: str = ''
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 14, 4)
        layout.setSpacing(16)
        heading = QHBoxLayout()
        self.back_button: PushButton = PushButton(FluentIcon.RETURN, '返回聊天', self)
        self.back_button.setAccessibleName('返回聊天')
        self.back_button.clicked.connect(self.back_requested.emit)
        self.back_button.hide()
        heading.addWidget(self.back_button)
        self.new_button: PushButton = PushButton(FluentIcon.ADD, '新对话', self)
        self.new_button.setFixedHeight(38)
        heading.addWidget(self.new_button, 1)
        layout.addLayout(heading)
        self.search: LineEdit = LineEdit(self)
        self.search.setPlaceholderText('搜索对话')
        self.search.setAccessibleName('搜索本地对话')
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        layout.addWidget(CaptionLabel('最近对话', self))
        self.list: QListWidget = QListWidget(self)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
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
        self.list.itemClicked.connect(self._activated)
        self.list.itemActivated.connect(self._activated)
        self.apply_theme()

    def set_conversations(self, conversations: list[dict[str, Any]], current: str) -> None:
        snapshot = [(item['id'], item['title']) for item in conversations]
        if snapshot == [(item['id'], item['title']) for item in self._conversations] and current == self._current:
            return
        self._conversations = [dict(item) for item in conversations]
        self._current = current
        self._update_items(preserve_position=True)

    def _filter(self) -> None:
        self._update_items(preserve_position=False)

    def _update_items(self, *, preserve_position: bool) -> None:
        """按会话身份复用条目，更新列表时保持用户看到的第一条及其位置。"""
        query = self.search.text().strip().casefold()
        first = next((self.list.item(row) for row in range(self.list.count())
                      if self.list.visualItemRect(self.list.item(row)).bottom() >= 0), None)
        anchor = (first.data(Qt.ItemDataRole.UserRole), self.list.visualItemRect(first).top()) if first else None
        position = self.list.verticalScrollBar().value()
        existing = {self.list.item(row).data(Qt.ItemDataRole.UserRole): self.list.item(row)
                    for row in range(self.list.count())}
        current_item = None
        with QSignalBlocker(self.list):
            visible = [item for item in self._conversations if not query or query in item['title'].casefold()]
            for row, conversation in enumerate(visible):
                item = existing.pop(conversation['id'], None)
                if item is None:
                    item = QListWidgetItem()
                elif self.list.row(item) != row:
                    self.list.takeItem(self.list.row(item))
                if self.list.row(item) != row:
                    self.list.insertItem(row, item)
                if item.text() != conversation['title']:
                    item.setText(conversation['title'])
                item.setData(Qt.ItemDataRole.UserRole, conversation['id'])
                item.setToolTip(conversation['title'])
                if conversation['id'] == self._current:
                    current_item = item
            for item in existing.values():
                self.list.takeItem(self.list.row(item))
            if self.list.currentItem() is not current_item:
                self.list.setCurrentItem(current_item)
            self.list.doItemsLayout()
            if preserve_position and anchor:
                target = next((self.list.item(row) for row in range(self.list.count())
                               if self.list.item(row).data(Qt.ItemDataRole.UserRole) == anchor[0]), None)
                if target:
                    self.list.scrollToItem(target, QAbstractItemView.ScrollHint.PositionAtTop)
                    bar = self.list.verticalScrollBar()
                    bar.setValue(bar.value() + self.list.visualItemRect(target).top() - anchor[1])
                else:
                    self.list.verticalScrollBar().setValue(position)
            elif not preserve_position:
                self.list.verticalScrollBar().setValue(0)
        self.empty.setText('没有匹配的对话' if query else '从一场新对话开始吧。')
        self.empty.setVisible(self.list.count() == 0)

    def _selected(self, item: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        if not self._compact and item and item.data(Qt.ItemDataRole.UserRole) != self._current:
            self.selected.emit(item.data(Qt.ItemDataRole.UserRole))

    def _activated(self, item: QListWidgetItem) -> None:
        if self._compact or item.data(Qt.ItemDataRole.UserRole) != self._current:
            self.selected.emit(item.data(Qt.ItemDataRole.UserRole))

    def set_compact(self, compact: bool) -> None:
        if self._compact == compact:
            return
        self._compact = compact
        if compact:
            self.setMinimumWidth(0)
            self.setMaximumWidth(16_777_215)
        else:
            self.setFixedWidth(190)
        self.back_button.setVisible(compact)
        self.layout().setContentsMargins(0, 0, 0 if compact else 14, 4)
        self.apply_theme()

    def set_busy(self, busy: bool) -> None:
        """阻止生成期间切会话，同时让窄窗的返回入口始终可用。"""
        for control in (self.new_button, self.list, self.search):
            control.setEnabled(not busy)

    def apply_theme(self) -> None:
        palette = skin_palette()
        text, hover, selected = palette.text, palette.hover, palette.selected
        edge = 'none' if self._compact else f'1px solid {palette.edge}'
        self.setStyleSheet(f'QFrame#chatHistory {{ background: transparent; border: none; border-right: {edge}; }} '
                           f'QListWidget {{ background: transparent; color: {text}; border: none; outline: none; }} '
                           'QListWidget::item { padding: 10px 8px; border-radius: 8px; } '
                           f'QListWidget::item:hover {{ background: {hover}; }} '
                           f'QListWidget::item:selected {{ background: {selected}; color: {text}; }}')
