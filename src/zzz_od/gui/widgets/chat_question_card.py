"""主窗口与桌宠复用的提问卡，仅在用户明确提交后发出答案。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    LineEdit,
    PrimaryPushButton,
    PushButton,
)

from zzz_od.gui.widgets.chat_combo_box import ChatComboBox
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_theme import apply_primary_skin, skin_palette


class ChatQuestionCard(RemielleCard):
    """选择只是回答问题，与操作确认分别处理；刷新同一问题时保留草稿。"""

    answered = Signal(str, object, str)
    skipped = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._question_id: str = ''
        self._options: list[dict[str, str]] = []
        self._allow_custom: bool = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        self.question_text: QPlainTextEdit = QPlainTextEdit(self)
        self.question_text.setReadOnly(True)
        self.question_text.setFixedHeight(52)
        self.question_text.setAccessibleName('蕾米埃尔的问题')
        layout.addWidget(self.question_text)
        row = QHBoxLayout()
        self.option_combo: ChatComboBox = ChatComboBox(self)
        self.option_combo.setAccessibleName('回答选项')
        self.custom_input: LineEdit = LineEdit(self)
        self.custom_input.setPlaceholderText('或自行填写回答')
        self.custom_input.setMaxLength(2000)
        row.addWidget(self.option_combo, 1)
        row.addWidget(self.custom_input, 1)
        layout.addLayout(row)
        self.description: CaptionLabel = CaptionLabel(self)
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        self.description.setWordWrap(True)
        self.description.setMaximumHeight(36)
        layout.addWidget(self.description)
        footer = QHBoxLayout()
        footer.addWidget(CaptionLabel('回答后继续对话；操作仍需另行确认', self), 1)
        self.skip_button: PushButton = PushButton('跳过', self)
        self.submit_button: PrimaryPushButton = PrimaryPushButton('提交回答', self)
        apply_primary_skin(self.submit_button)
        footer.addWidget(self.skip_button)
        footer.addWidget(self.submit_button)
        layout.addLayout(footer)
        self.option_combo.currentIndexChanged.connect(self._choice_changed)
        self.custom_input.textChanged.connect(self._update_submit)
        self.custom_input.textEdited.connect(self._custom_edited)
        self.submit_button.clicked.connect(self._submit)
        self.skip_button.clicked.connect(self._skip)
        self.hide()

    def set_question(self, question: dict[str, Any] | None) -> None:
        """没有问题就清除旧卡，已有草稿不被同一轮的来源更新覆盖。"""
        self.setVisible(question is not None)
        if question is None:
            self._question_id = ''
            self.question_text.clear()
            self.custom_input.clear()
            return
        if self._question_id != question['id']:
            self._question_id = question['id']
            self._options = question['options']
            self._allow_custom = question['allow_custom']
            self.question_text.setPlainText(question['question'])
            self.option_combo.blockSignals(True)
            self.option_combo.clear()
            self.option_combo.addItem('请选择一个回答', userData=None)
            for option in self._options:
                self.option_combo.addItem(option['label'], userData=option['id'])
            self.option_combo.setCurrentIndex(0)
            self.option_combo.blockSignals(False)
            self.custom_input.clear()
            self.custom_input.setVisible(self._allow_custom)
            self.description.clear()
        self.skip_button.setEnabled(True)
        self._update_submit()

    def apply_theme(self) -> None:
        """提问正文始终按纯文本显示。"""
        palette = skin_palette()
        self.question_text.setStyleSheet(
            f'QPlainTextEdit {{ background: {palette.panel_top}; color: {palette.text}; '
            f'border: 1px solid {palette.edge}; border-radius: 6px; padding: 5px; }}')

    def _update_submit(self) -> None:
        self.submit_button.setEnabled(bool(self._question_id) and (
            self.option_combo.currentData() is not None or self._allow_custom and bool(self.custom_input.text().strip())))

    def _choice_changed(self, index: int) -> None:
        if index > 0:
            self.custom_input.clear()
        text = self._options[index - 1].get('description', '') if 0 < index <= len(self._options) else ''
        self.description.setText(text)
        self.description.setToolTip(text)
        self._update_submit()

    def _custom_edited(self, text: str) -> None:
        if text and self.option_combo.currentIndex() > 0:
            self.option_combo.setCurrentIndex(0)
        self._update_submit()

    def _submit(self) -> None:
        if self.submit_button.isEnabled():
            self.submit_button.setEnabled(False)
            self.skip_button.setEnabled(False)
            self.answered.emit(self._question_id, self.option_combo.currentData(), self.custom_input.text().strip())

    def _skip(self) -> None:
        if self._question_id:
            self.submit_button.setEnabled(False)
            self.skip_button.setEnabled(False)
            self.skipped.emit(self._question_id)
