"""共享清单的本地编辑器。只发出一项变更，真实状态由控制器回传。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    CheckBox,
    FluentIcon,
    SpinBox,
    TransparentToolButton,
)

from zzz_od.gui.widgets.chat_combo_box import ChatComboBox
from zzz_od.gui.widgets.remielle_theme import skin_palette


def _caption(parent: QWidget) -> CaptionLabel:
    label = CaptionLabel(parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class _TaskRow(QWidget):
    changed = Signal(str, str)

    def __init__(self, key: str, name: str, parent: QWidget) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(0)
        line = QHBoxLayout()
        line.setSpacing(4)
        self.check = CheckBox(name, self)
        self.check.clicked.connect(lambda: self.changed.emit('toggle', key))
        line.addWidget(self.check)
        line.addStretch()
        self.up = TransparentToolButton(FluentIcon.UP, self)
        self.down = TransparentToolButton(FluentIcon.DOWN, self)
        for button, verb, action in ((self.up, '上移', 'up'), (self.down, '下移', 'down')):
            button.setToolTip(verb + name)
            button.setAccessibleName(verb + name)
            button.setIconSize(QSize(14, 14))
            button.setFixedSize(32, 30)
            button.clicked.connect(lambda _checked=False, op=action: self.changed.emit(op, key))
            line.addWidget(button)
        layout.addLayout(line)
        self.reason = _caption(self)
        self.reason.setContentsMargins(29, 0, 0, 3)
        layout.addWidget(self.reason)

    def sync(self, row: dict[str, Any], position: int, count: int) -> None:
        self.check.setText(row['name'])
        self.check.setChecked(row['checked'])
        self.up.setEnabled(position > 0)
        self.down.setEnabled(position + 1 < count)
        self.reason.setText(row['reason'])
        self.reason.setVisible(bool(row['reason']))
        palette = skin_palette()
        color = {'skip': palette.gold, 'blocked': palette.error}.get(row['state'], palette.muted)
        self.reason.setTextColor(color, color)


class ChatTaskPlan(QWidget):
    edited = Signal(str, int, str, object)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.identity = ''
        self.revision = 0
        self.rows: dict[str, _TaskRow] = {}
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(8)
        self.list_layout = QVBoxLayout()
        self.list_layout.setSpacing(2)
        body.addLayout(self.list_layout)
        self.add = ChatComboBox(self)
        self.add.setAccessibleName('添加任务')
        body.addWidget(self.add)
        self.charge = QWidget(self)
        details = QVBoxLayout(self.charge)
        details.setContentsMargins(0, 4, 0, 0)
        details.setSpacing(8)
        self.mission = ChatComboBox(self.charge)
        self.mission.setAccessibleName('本次副本')
        details.addWidget(self.mission)
        quantity = QHBoxLayout()
        self.times = SpinBox(self.charge)
        self.times.setRange(1, 99)
        self.times.setSuffix(' 次')
        self.times.setAccessibleName('本次刷本次数')
        self.times.setFixedWidth(122)
        self.until_empty = CheckBox('用到电量不足', self.charge)
        self.until_empty.setToolTip('仅用当前电量，最多 99 次，不使用储蓄电量或电池')
        quantity.addWidget(self.times)
        quantity.addWidget(self.until_empty)
        quantity.addStretch()
        details.addLayout(quantity)
        self.note = _caption(self.charge)
        details.addWidget(self.note)
        body.addWidget(self.charge)
        self.warning = _caption(self)
        body.addWidget(self.warning)
        self.add.currentIndexChanged.connect(lambda i: self._choose('add', self.add, i))
        self.mission.currentIndexChanged.connect(lambda i: self._choose('mission', self.mission, i))
        self.times.valueChanged.connect(lambda value: self._edit('times', value))
        self.until_empty.clicked.connect(lambda value: self._edit('until_empty', value))

    def _edit(self, action: str, value: object) -> None:
        self.edited.emit(self.identity, self.revision, action, value)

    def _choose(self, action: str, combo: ChatComboBox, index: int) -> None:
        if index > 0:
            self._edit(action, combo.currentData())
        elif action == 'mission':
            with QSignalBlocker(combo):
                combo.setCurrentIndex(combo.findData(self._mission_id))

    @staticmethod
    def _choices(combo: ChatComboBox, title: str, choices: list[dict[str, str]], key: str, current: str = '') -> None:
        with QSignalBlocker(combo):
            if combo.count() != len(choices) + 1 or any(
                    combo.itemData(i) != row['id'] or combo.itemText(i) != row[key] for i, row in enumerate(choices, 1)):
                combo.clear()
                combo.addItem(title, userData='')
                for row in choices:
                    combo.addItem(row[key], userData=row['id'])
            combo.setCurrentIndex(max(0, combo.findData(current)))

    def sync(self, identity: str, view: dict[str, Any], warning: str = '') -> None:
        self.identity, self.revision = identity, view['revision']
        keys = [row['id'] for row in view['rows']]
        for key in self.rows.keys() - set(keys):
            old = self.rows.pop(key)
            self.list_layout.removeWidget(old)
            old.hide()
            old.deleteLater()
        for pos, row in enumerate(view['rows']):
            key = row['id']
            if key not in self.rows:
                widget = self.rows[key] = _TaskRow(key, row['name'], self)
                widget.changed.connect(self._edit)
            widget = self.rows[key]
            if self.list_layout.indexOf(widget) != pos:
                self.list_layout.insertWidget(pos, widget)
            widget.sync(row, pos, len(keys))
        self._choices(self.add, '＋ 添加任务', view['choices'], 'name')
        self.add.setVisible(bool(view['choices']))
        self.charge.setVisible(any(row['id'] == 'charge_plan' and row['checked'] for row in view['rows']))
        self._mission_id = view['mission_id']
        self._choices(self.mission, '选择副本或材料', view['missions'], 'label', self._mission_id)
        with QSignalBlocker(self.times):
            self.times.setValue(view['times'])
        self.until_empty.setChecked(view['until_empty'])
        self.times.setEnabled(not view['until_empty'])
        self.note.setText((view['combat'] + ' · ' if view['combat'] else '') + '不自动补电')
        warning = warning or view['warning']
        self.warning.setText(warning)
        self.warning.setVisible(bool(warning))
        palette = skin_palette()
        self.warning.setTextColor(palette.error, palette.error)
        self.note.setTextColor(palette.muted, palette.muted)
