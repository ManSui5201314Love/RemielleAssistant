"""规划可手动勾选，程序和游戏来源只读。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.generative_ui.theme import plain_label
from zzz_od.gui.widgets.remielle_theme import skin_palette


class ChecklistBox(QCheckBox):
    """用原生勾选框承载可换行的纯文字标签，整行可点击。"""

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__('', parent)
        self.caption: QLabel = plain_label(text, self)
        self.caption.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 3, 0, 3)
        layout.addWidget(self.caption)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def hitButton(self, point: QPoint) -> bool:
        return self.rect().contains(point)

    def minimumSizeHint(self) -> QSize:
        return self.layout().minimumSize()

    def sizeHint(self) -> QSize:
        return QSize(240, max(32, self.caption.heightForWidth(212) + 6))


class ChecklistComponent(ComponentWidget):
    """勾选只改变此回复的规划状态，不修改任何任务运行记录。"""

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(data, state, parent)
        planning = data['props']['origin'] == 'planning'
        self.flow.addWidget(plain_label('个人规划 · 勾选只保存在此对话中' if planning else '查询快照 · 实际记录只读', self, secondary=True))
        self.boxes: dict[str, QCheckBox] = {}
        last_group = None
        for item in data['props']['items']:
            group = item.get('group', '')
            if group and group != last_group:
                self.flow.addWidget(plain_label(group, self, secondary=True))
            last_group = group
            box = ChecklistBox(item['label'], self)
            box.setEnabled(planning)
            box.setAccessibleName(item['label'])
            box.setToolTip(item['label'])
            box.setMinimumHeight(32)
            self.boxes[item['id']] = box
            self.flow.addWidget(box)
            box.toggled.connect(self._changed)
        self.count: QLabel = plain_label('', self, secondary=True)
        self.progress: QProgressBar = QProgressBar(self)
        self.progress.setRange(0, len(self.boxes))
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.flow.addWidget(self.count)
        self.flow.addWidget(self.progress)
        self.sync_state()
        self.apply_theme()

    def _changed(self) -> None:
        if not self._syncing:
            self.commit({'checked': [identity for identity, box in self.boxes.items() if box.isChecked()]})
            self._progress()

    def _progress(self) -> None:
        total = len(self.state['checked'])
        unknown = sum(item['done'] is None for item in self.data['props']['items'])
        self.count.setText(f'{total} / {len(self.boxes)} 项已勾选' + (f' · {unknown} 项未知' if unknown else ''))
        self.progress.setValue(total)

    def sync_state(self) -> None:
        previous = self._syncing
        self._syncing = True
        for identity, box in self.boxes.items():
            item = next(item for item in self.data['props']['items'] if item['id'] == identity)
            if item['done'] is None:
                box.setTristate(True)
                box.setCheckState(Qt.CheckState.PartiallyChecked)
            else:
                box.setChecked(identity in self.state['checked'])
        self._progress()
        self._syncing = previous

    def apply_theme(self) -> None:
        super().apply_theme()
        palette = skin_palette()
        for box in self.boxes.values():
            box.setStyleSheet(f'QCheckBox {{ color: {palette.text}; background: transparent; spacing: 10px; }} QCheckBox:focus {{ outline: 1px solid {palette.violet}; }}')
        self.progress.setStyleSheet(f'QProgressBar {{ background: {palette.hover}; border: none; border-radius: 2px; }} QProgressBar::chunk {{ background: {palette.aqua}; border-radius: 2px; }}')
