"""当前账号的原生记忆管理，不建立独立配置或模型调用。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    LineEdit,
    MessageBox,
    PlainTextEdit,
    PrimaryPushButton,
    PushButton,
    SwitchButton,
    TitleLabel,
    qconfig,
)

from zzz_od.ai.memory import KINDS
from zzz_od.gui.widgets.remielle_theme import (
    apply_control_skin,
    apply_primary_skin,
    skin_palette,
)

if TYPE_CHECKING:
    from zzz_od.gui.services.chat_controller import ChatController


class ChatMemoryDialog(QDialog):
    """同值刷新保留草稿；账号变化必须清理私人内容和操作身份。"""

    def __init__(self, controller: ChatController, parent: QWidget) -> None:
        super().__init__(parent)
        self.controller: ChatController = controller
        self._account: int = -1
        self._revision: str | None = None
        self._data: dict[str, Any] = {}
        self._selected: str = ''
        self._dirty: bool = False
        self._syncing: bool = False
        self.setWindowTitle('长期记忆 · 蕾米埃尔')
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(340, 520)
        self.resize(640, 680)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(TitleLabel('长期记忆', self), 1)
        self.enabled_switch: SwitchButton = SwitchButton(self)
        self.enabled_switch.setAccessibleName('自动保存与使用长期记忆')
        self.enabled_switch.setOnText('已开启')
        self.enabled_switch.setOffText('已关闭')
        top.addWidget(self.enabled_switch)
        layout.addLayout(top)
        self.search: LineEdit = LineEdit(self)
        self.search.setPlaceholderText('搜索记住的事')
        self.search.setAccessibleName('搜索长期记忆')
        layout.addWidget(self.search)
        self.status: CaptionLabel = CaptionLabel(self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.entries: QListWidget = QListWidget(self)
        self.entries.setWordWrap(True)
        self.entries.setMinimumHeight(100)
        self.entries.setAccessibleName('当前账号的记忆条目')
        layout.addWidget(self.entries, 1)
        self.topic: LineEdit = LineEdit(self)
        self.topic.setPlaceholderText('主题')
        self.topic.setMaxLength(80)
        self.topic.setAccessibleName('记忆主题')
        layout.addWidget(self.topic)
        self.body: PlainTextEdit = PlainTextEdit(self)
        self.body.setPlaceholderText('选择一条记忆，即可修改内容')
        self.body.setAccessibleName('记忆内容')
        self.body.setFixedHeight(100)
        layout.addWidget(self.body)
        self.expiration: LineEdit = LineEdit(self)
        self.expiration.setPlaceholderText('约定截止日：YYYY-MM-DD，留空则不设')
        self.expiration.setAccessibleName('约定截止日')
        self.expiration.setMaxLength(10)
        self.expiration.hide()
        layout.addWidget(self.expiration)
        self.source: CaptionLabel = CaptionLabel(self)
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.source.setWordWrap(True)
        layout.addWidget(self.source)
        tools = QHBoxLayout()
        self.delete_button: PushButton = PushButton('删除这条', self)
        self.clear_button: PushButton = PushButton('清空记忆', self)
        tools.addWidget(self.delete_button)
        tools.addWidget(self.clear_button)
        tools.addStretch()
        self.discard_button: PushButton = PushButton('撤销修改', self)
        tools.addWidget(self.discard_button)
        layout.addLayout(tools)
        footer = QHBoxLayout()
        footer.addStretch()
        close = PushButton('关闭', self)
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        self.save_button: PrimaryPushButton = PrimaryPushButton('保存修改', self)
        footer.addWidget(self.save_button)
        layout.addLayout(footer)
        self.search.textChanged.connect(self._filter)
        self.entries.currentItemChanged.connect(self._select)
        self.topic.textChanged.connect(self._edited)
        self.body.textChanged.connect(self._edited)
        self.expiration.textChanged.connect(self._edited)
        self.enabled_switch.checkedChanged.connect(self._toggle)
        self.save_button.clicked.connect(self._save)
        self.discard_button.clicked.connect(self._discard)
        self.delete_button.clicked.connect(self._delete)
        self.clear_button.clicked.connect(self._clear)
        controller.memory_changed.connect(self.sync)
        controller.account_data_removed.connect(self._removed_account)
        controller.busy_changed.connect(self._busy)
        qconfig.themeChangedFinished.connect(self.apply_theme)
        apply_control_skin(self)
        self.apply_theme()

    def open_memory(self) -> None:
        self._dirty = False
        self.sync(force=True)
        self.show()
        self.raise_()
        self.activateWindow()

    def _removed_account(self, account: int) -> None:
        if account == self._account:
            self._dirty, self._selected = False, ''
            self.sync(force=True)

    def sync(self, *, force: bool = False) -> None:
        data = self.controller.memory_snapshot()
        changed_account = self._account != self.controller.account_id
        if not force and not changed_account and data.get('revision') == self._revision:
            self._busy(self.controller.busy)
            return
        if changed_account:
            self._dirty, self._selected = False, ''
            self.search.clear()
        if self._dirty and not force:
            self.status.setText('记忆已在其他窗口变化。草稿仍保留，请撤销后重新读取再修改。')
            return
        self._syncing = True
        self._account = self.controller.account_id
        self._data = data
        self._revision = data.get('revision')
        with QSignalBlocker(self.enabled_switch):
            self.enabled_switch.setChecked(data['enabled'])
        self.status.setText(data.get('error') or (f'当前账号记住了 {len(data["entries"])} 件事。' if data['enabled'] else '记忆已关闭：不读取、不自动保存；已有条目仍可整理。'))
        self._filter()
        self._syncing = False
        self._busy(self.controller.busy)

    def _filter(self) -> None:
        query = self.search.text().strip().casefold()
        selected = self._selected
        with QSignalBlocker(self.entries):
            self.entries.clear()
            for entry in self._data.get('entries', []):
                if query and query not in (entry['topic'] + entry['text']).casefold():
                    continue
                item = QListWidgetItem(f'{KINDS[entry["kind"]]} · {entry["topic"]}\n{entry["text"][:100]}')
                item.setData(Qt.ItemDataRole.UserRole, entry['id'])
                item.setToolTip(entry['text'])
                item.setSizeHint(QSize(0, 64))
                self.entries.addItem(item)
                if entry['id'] == selected:
                    self.entries.setCurrentItem(item)
            if self.entries.currentItem() is None and self.entries.count():
                self.entries.setCurrentRow(0)
        if not self._dirty:
            self._show_entry(self.entries.currentItem())
        if not self.entries.count() and not self._data.get('error'):
            self.status.setText('没有匹配的记忆。' if query else '还没有长期记忆，聊到稳定偏好时会逐渐记住。')
        elif not self._data.get('error'):
            self.status.setText(f'当前显示 {self.entries.count()} / {len(self._data.get("entries", []))} 件记忆。' if self._data.get('enabled') else '记忆已关闭：不读取、不自动保存；已有条目仍可整理。')

    def _select(self, current: QListWidgetItem | None, previous: QListWidgetItem | None) -> None:
        if self._dirty and previous is not None:
            if not MessageBox('放弃修改', '这条记忆尚未保存，放弃修改并查看另一条？', self).exec():
                with QSignalBlocker(self.entries):
                    self.entries.setCurrentItem(previous)
                return
        self._dirty = False
        self._show_entry(current)

    def _show_entry(self, item: QListWidgetItem | None) -> None:
        self._selected = item.data(Qt.ItemDataRole.UserRole) if item is not None else ''
        entry = next((value for value in self._data.get('entries', []) if value['id'] == self._selected), None)
        self._syncing = True
        self.topic.setText(entry['topic'] if entry else '')
        self.body.setPlainText(entry['text'] if entry else '')
        self.expiration.setVisible(bool(entry and entry['kind'] == 'commitment'))
        self.expiration.setText(entry.get('expires_on') or '' if entry else '')
        source = entry['source'] if entry else None
        if source:
            origin = '你在记忆管理中手动修改' if source.get('origin') == 'manual' else f'你曾说：{source["quote"]}'
            self.source.setText(f'{origin[:160]}\n更新于 {entry["updated_at"][:16].replace("T", " ")}')
            self.source.setToolTip(origin)
        else:
            self.source.clear()
            self.source.setToolTip('')
        self._dirty = False
        self._syncing = False
        self._busy(self.controller.busy)

    def _edited(self) -> None:
        if not self._syncing and self._selected:
            self._dirty = True
        self._busy(self.controller.busy)

    def _busy(self, busy: bool) -> None:
        valid = bool(self._selected) and not busy
        self.topic.setEnabled(valid)
        self.body.setEnabled(valid)
        self.expiration.setEnabled(valid)
        self.enabled_switch.setEnabled(not busy and not self._dirty and self._revision is not None)
        self.enabled_switch.setToolTip('先保存或撤销当前修改' if self._dirty else '关闭后停止读取与自动保存，保留已有条目')
        self.delete_button.setEnabled(valid)
        self.clear_button.setEnabled(not busy and bool(self._data.get('entries') or self._data.get('error')))
        self.save_button.setEnabled(valid and self._dirty and bool(self.topic.text().strip()) and 0 < len(self.body.toPlainText()) <= 400)
        self.discard_button.setEnabled(self._dirty and not busy)
        self.search.setEnabled(not self._dirty)

    def _save(self) -> None:
        if self.controller.edit_memory(self._account, self._revision, self._selected, self.topic.text(), self.body.toPlainText(),
                                       self.expiration.text().strip() or None):
            self._dirty = False
            self.sync(force=True)
            self.status.setText('已保存修改。下一次对话会使用更正后的内容。')
        else:
            self.status.setText(self.controller.status_text)

    def _discard(self) -> None:
        self._dirty = False
        self.sync(force=True)

    def _toggle(self, checked: bool) -> None:
        if self._syncing:
            return
        if not self.controller.set_memory_enabled(self._account, self._revision, checked):
            with QSignalBlocker(self.enabled_switch):
                self.enabled_switch.setChecked(not checked)
            self.status.setText(self.controller.status_text)
        else:
            self._dirty = False
            self.sync(force=True)

    def _delete(self) -> None:
        if self._selected and MessageBox('删除记忆', '删除这条长期记忆？原聊天正文仍然保留，旧聊天不会自动重新导入。', self).exec():
            if self.controller.delete_memory(self._account, self._revision, self._selected):
                self._dirty = False
                self.sync(force=True)
            else:
                self.status.setText(self.controller.status_text)

    def _clear(self) -> None:
        if MessageBox('清空长期记忆', '永久清空当前账号与蕾米埃尔的全部长期记忆？其他账号与聊天记录保留。', self).exec():
            if self.controller.clear_memories(self._account, self._revision):
                self._dirty = False
                self.sync(force=True)
            else:
                self.status.setText(self.controller.status_text)

    def apply_theme(self) -> None:
        palette = skin_palette()
        self.setStyleSheet(f'QDialog {{ background: {palette.panel_top}; }} '
                           f'QListWidget {{ background: transparent; color: {palette.text}; border: 0; }} '
                           'QListWidget::item { padding: 8px 4px; border: none; } '
                           f'QListWidget::item:selected {{ background: {palette.hover}; color: {palette.text}; }}')
        for caption in (self.source, self.status):
            caption.setTextColor(palette.muted, palette.muted)
        apply_primary_skin(self.save_button)
