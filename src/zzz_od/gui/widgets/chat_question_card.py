"""嵌入对话流的提问，所有选项直接展示且不替用户预选。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import CaptionLabel, LineEdit, PrimaryPushButton, PushButton

from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_theme import apply_primary_skin, skin_palette


class ChatQuestionCard(RemielleCard):
    """答案必须明确提交，刷新同一问题时保留选择与自行填写的草稿。"""

    answered = Signal(str, object, str)
    skipped = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, tone='violet')
        self._question_id: str = ''
        self._choice: str | None = None
        self._allow_custom: bool = False
        self._submitted: bool = False
        self.option_buttons: list[QPushButton] = []
        self.option_group: QButtonGroup = QButtonGroup(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        layout.addWidget(CaptionLabel('蕾米埃尔想问你', self))
        self.question_text: QLabel = QLabel(self)
        self.question_text.setTextFormat(Qt.TextFormat.PlainText)
        self.question_text.setWordWrap(True)
        self.question_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.question_text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.question_text.setAccessibleName('蕾米埃尔的问题')
        layout.addWidget(self.question_text)
        self.options_layout: QVBoxLayout = QVBoxLayout()
        self.options_layout.setSpacing(8)
        layout.addLayout(self.options_layout)
        self.custom_input: LineEdit = LineEdit(self)
        self.custom_input.setPlaceholderText('有别的想法？也可以自己填写')
        self.custom_input.setMaxLength(2000)
        layout.addWidget(self.custom_input)
        footer = QHBoxLayout()
        note = CaptionLabel('回答后继续；回答不改变工具授权设置', self)
        note.setWordWrap(True)
        footer.addWidget(note, 1)
        self.skip_button: PushButton = PushButton('跳过', self)
        self.submit_button: PrimaryPushButton = PrimaryPushButton('提交回答', self)
        apply_primary_skin(self.submit_button)
        footer.addWidget(self.skip_button)
        footer.addWidget(self.submit_button)
        layout.addLayout(footer)
        self.custom_input.textEdited.connect(self._custom_edited)
        self.custom_input.textChanged.connect(self._update_submit)
        self.custom_input.returnPressed.connect(self._submit)
        self.submit_button.clicked.connect(self._submit)
        self.skip_button.clicked.connect(self._skip)
        self.hide()

    def set_question(self, question: dict[str, Any] | None) -> None:
        self.setVisible(question is not None)
        if question is None:
            self._question_id = ''
            self._choice = None
            return
        if self._question_id == question['id']:
            return
        self._question_id = question['id']
        self._choice = None
        self._submitted = False
        self._allow_custom = question['allow_custom']
        self.question_text.setText(question['question'])
        while self.options_layout.count():
            button = self.options_layout.takeAt(0).widget()
            self.option_group.removeButton(button)
            button.deleteLater()
        self.option_buttons = []
        for index, option in enumerate(question['options'], 1):
            button = QPushButton(self)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(option['label'])
            button.setToolTip(option['label'] + '\n' + option.get('description', ''))
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
            inside = QVBoxLayout(button)
            inside.setContentsMargins(14, 10, 14, 10)
            inside.setSpacing(4)
            label = QLabel(f"{index:02d}   {option['label']}", button)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            inside.addWidget(label)
            if option.get('description'):
                description = QLabel(option['description'], button)
                description.setObjectName('optionDescription')
                description.setTextFormat(Qt.TextFormat.PlainText)
                description.setWordWrap(True)
                description.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                description.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                inside.addWidget(description)
            self.option_group.addButton(button)
            self.options_layout.addWidget(button)
            button.clicked.connect(lambda checked=False, value=option['id']: self._select(value))
            self.option_buttons.append(button)
        self.custom_input.clear()
        self.custom_input.setVisible(self._allow_custom)
        self.custom_input.setEnabled(True)
        self.skip_button.setEnabled(True)
        self._update_submit()
        self.apply_theme()

    def _select(self, choice: str) -> None:
        self._choice = choice
        self.custom_input.clear()
        self._update_submit()

    def _custom_edited(self, text: str) -> None:
        if text:
            self._choice = None
            self.option_group.setExclusive(False)
            for button in self.option_buttons:
                button.setChecked(False)
            self.option_group.setExclusive(True)
        self._update_submit()

    def _update_submit(self) -> None:
        self.submit_button.setEnabled(not self._submitted and bool(self._question_id) and bool(
            self._choice is not None or self._allow_custom and self.custom_input.text().strip()))

    def _lock(self) -> None:
        self._submitted = True
        for widget in [*self.option_buttons, self.custom_input, self.submit_button, self.skip_button]:
            widget.setEnabled(False)

    def retry_submission(self, request_id: str) -> None:
        """控制器拒绝无效回答时恢复编辑，失效卡片不再解锁。"""
        if request_id != self._question_id:
            return
        self._submitted = False
        for widget in [*self.option_buttons, self.custom_input, self.skip_button]:
            widget.setEnabled(True)
        self._update_submit()

    def _submit(self) -> None:
        if self.submit_button.isEnabled():
            self._lock()
            self.answered.emit(self._question_id, self._choice, self.custom_input.text().strip())

    def _skip(self) -> None:
        if self._question_id and not self._submitted:
            self._lock()
            self.skipped.emit(self._question_id)

    def apply_theme(self) -> None:
        palette = skin_palette()
        self.question_text.setStyleSheet(f'color: {palette.text}; background: transparent; font-size: 13pt;')
        for button in self.option_buttons:
            button.setStyleSheet(f'QPushButton {{ background: {palette.panel_top}; border: 1px solid {palette.edge}; '
                                 'border-radius: 9px; } '
                                 f'QPushButton:checked {{ background: {palette.selected}; border: 2px solid {palette.violet}; }} '
                                 f'QPushButton:hover {{ border-color: {palette.violet}; }} '
                                 f'QPushButton:focus {{ border: 2px solid {palette.violet}; }} '
                                 f'QLabel {{ background: transparent; border: none; color: {palette.text}; font-size: 13pt; }} '
                                 f'QLabel#optionDescription {{ color: {palette.muted}; font-size: 10.5pt; }}')
