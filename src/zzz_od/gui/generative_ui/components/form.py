"""本地表单与明确提交的 Agent 表单，未填写时不代选默认答案。"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from zzz_od.ai.generative_ui.state import validate_form_values
from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.generative_ui.controls import NumberInput, NumericSlider
from zzz_od.gui.generative_ui.theme import ResponsiveGrid, SemanticButton, plain_label
from zzz_od.gui.widgets.remielle_theme import skin_palette


class FormComponent(ComponentWidget):
    """Agent 模式只有持有当前请求身份才能提交，历史表单只显示记录。"""

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(data, state, parent)
        self.inputs: dict[str, QWidget] = {}
        self.choices: dict[str, dict[str, SemanticButton]] = {}
        self.groups: list[QButtonGroup] = []
        self._request_id: str | None = None
        self._submitted: bool = False
        for field in data['props']['fields']:
            identity, kind = field['id'], field['type']
            self.flow.addWidget(plain_label(field['label'] + (' *' if field['required'] else ''), self))
            widget = self._make_input(field)
            widget.setAccessibleName(field['label'])
            widget.setMinimumWidth(0)
            self.inputs[identity] = widget
            self.flow.addWidget(widget)
            if kind in {'number', 'slider'}:
                self.flow.addWidget(plain_label(f'范围 {field["minimum"]:g}–{field["maximum"]:g}，步长 {field["step"]:g}', self, secondary=True))
        self.feedback: QLabel = plain_label('', self, secondary=True)
        self.flow.addWidget(self.feedback)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.cancel_button: QPushButton = QPushButton('取消', self)
        self.submit_button: QPushButton = QPushButton('提交回答' if data['props']['mode'] == 'agent' else '保存本地选择', self)
        for button in (self.cancel_button, self.submit_button):
            button.setMinimumHeight(34)
            buttons.addWidget(button)
        self.flow.addLayout(buttons)
        self.submit_button.clicked.connect(self._submit)
        self.cancel_button.clicked.connect(lambda: self._submit(cancelled=True))
        self.sync_state()
        self.apply_theme()

    def _make_input(self, field: dict[str, Any]) -> QWidget:
        identity, kind = field['id'], field['type']
        if kind == 'select':
            combo = QComboBox(self)
            combo.addItem('请选择…', None)
            for option in field['options']:
                combo.addItem(option['label'], option['id'])
            combo.currentIndexChanged.connect(lambda index: self._edit(identity, combo.currentData()))
            return combo
        if kind in {'single', 'multi'}:
            buttons = {option['id']: SemanticButton(option['label'], self) for option in field['options']}
            self.choices[identity] = buttons
            if kind == 'single':
                group = QButtonGroup(self)
                self.groups.append(group)
                for button in buttons.values():
                    group.addButton(button)
            for choice, button in buttons.items():
                if kind == 'single':
                    button.clicked.connect(lambda checked=False, key=choice: self._edit(identity, key))
                else:
                    button.toggled.connect(lambda checked=False: self._edit(identity, [key for key, item in buttons.items() if item.isChecked()]))
            return ResponsiveGrid(list(buttons.values()), self, minimum_column=160, maximum_columns=3)
        if kind == 'number':
            spin = NumberInput(self)
            spin.setRange(field['minimum'], field['maximum'])
            spin.setDecimals(3)
            spin.setSingleStep(field['step'])
            spin.setKeyboardTracking(False)
            spin.setSpecialValueText('请输入…')
            spin.setValue(field['minimum'])
            spin.valueChanged.connect(lambda value: self._edit(identity, value))
            spin.editingFinished.connect(lambda: self._edit(identity, spin.value()))
            return spin
        if kind == 'slider':
            slider = NumericSlider(field['minimum'], field['maximum'], field['step'], self)
            slider.valueChanged.connect(lambda value: self._edit(identity, value))
            return slider
        if kind == 'date':
            edit = QDateEdit(self)
            edit.setCalendarPopup(True)
            edit.setDisplayFormat('yyyy-MM-dd')
            edit.setMinimumDate(QDate(1900, 1, 1))
            edit.setSpecialValueText('选择日期…')
            edit.setDate(edit.minimumDate())
            edit.dateChanged.connect(lambda value: self._edit(identity, value.toString('yyyy-MM-dd')))
            return edit
        edit = QLineEdit(self)
        edit.setMaxLength(1000)
        edit.setPlaceholderText('HH:MM，例如 20:00' if kind == 'time' else '自行填写…')
        edit.textChanged.connect(lambda value: self._edit(identity, value))
        return edit

    def _edit(self, identity: str, value: Any) -> None:
        if self._syncing:
            return
        values = deepcopy(self.state['values'])
        if value is None:
            values.pop(identity, None)
        else:
            values[identity] = value
        # 日期时间文字可有未输入完的草稿，提交时才报告错误。
        try:
            validate_form_values(self.data, values, partial=True)
        except ValueError:
            self.feedback.setText('请补全输入后再提交。')
            self.submit_button.setEnabled(False)
            return
        self.commit({'values': values, 'status': 'editing'})
        self.feedback.clear()
        self._availability()

    def set_active_form(self, request_id: str | None) -> None:
        self._request_id = request_id
        self._availability()

    def _availability(self) -> None:
        editing = self.state['status'] == 'editing' and not self._submitted
        active = editing and (self.data['props']['mode'] == 'local' or self._request_id is not None)
        for widget in self.inputs.values():
            widget.setEnabled(active)
        valid = True
        try:
            validate_form_values(self.data, self.state['values'])
        except ValueError:
            valid = False
        self.submit_button.setEnabled(active and valid)
        self.cancel_button.setEnabled(active)
        if not editing:
            self.feedback.setText({'submitted': '已提交', 'cancelled': '已取消', 'expired': '已超时'}.get(self.state['status'], ''))
        elif self.data['props']['mode'] == 'agent' and not self._request_id:
            self.feedback.setText('历史表单 · 不会重新发送或执行操作')

    def _submit(self, checked: bool = False, *, cancelled: bool = False) -> None:
        if self._submitted or not (self.cancel_button.isEnabled() if cancelled else self.submit_button.isEnabled()):
            return
        values = deepcopy(self.state['values'])
        if self.data['props']['mode'] == 'agent':
            if self._request_id is None:
                return
            self._submitted = True
            self._availability()
            self.form_submitted.emit(self._request_id, values, cancelled)
        else:
            self.commit({'values': values, 'status': 'cancelled' if cancelled else 'submitted'})
            self._availability()

    def sync_state(self) -> None:
        syncing = self._syncing
        self._syncing = True
        for field in self.data['props']['fields']:
            identity, kind = field['id'], field['type']
            value = self.state['values'].get(identity)
            widget = self.inputs[identity]
            if kind == 'select':
                widget.setCurrentIndex(max(0, widget.findData(value)))
            elif kind in {'single', 'multi'}:
                for key, button in self.choices[identity].items():
                    button.setChecked(key in (value or []) if kind == 'multi' else key == value)
            elif kind == 'number' or kind == 'slider':
                widget.setValue(field['minimum'] if value is None else value)
            elif kind == 'date':
                widget.setDate(widget.minimumDate() if value is None else QDate.fromString(value, 'yyyy-MM-dd'))
            else:
                widget.setText(value or '')
        self._syncing = syncing
        self._availability()

    def apply_theme(self) -> None:
        super().apply_theme()
        palette = skin_palette()
        for widget in self.inputs.values():
            if not isinstance(widget, ResponsiveGrid):
                widget.setStyleSheet(f'color: {palette.text}; background: {palette.panel_top}; border: 1px solid {palette.edge}; border-radius: 6px; padding: 6px;')
        for button in (self.submit_button, self.cancel_button):
            button.setStyleSheet(f'QPushButton {{ color: {palette.text}; background: {palette.hover}; border: 1px solid {palette.edge}; border-radius: 7px; padding: 6px 12px; }} '
                                f'QPushButton:focus {{ border: 2px solid {palette.violet}; }} QPushButton:disabled {{ color: {palette.muted}; }}')
