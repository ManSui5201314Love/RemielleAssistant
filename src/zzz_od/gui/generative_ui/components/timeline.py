"""有明确时间和状态的纵向时间轴。"""
from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QButtonGroup, QLabel, QWidget

from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.generative_ui.theme import SemanticButton, plain_label


class TimelineComponent(ComponentWidget):
    """点选查看详情，时间文本不会被当成定时计划自动执行。"""

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(data, state, parent)
        self.events: list[dict[str, Any]] = data['props']['events']
        self.buttons: list[SemanticButton] = []
        self.group: QButtonGroup = QButtonGroup(self)
        for index, event in enumerate(self.events):
            status = {'planned': '计划', 'running': '进行中', 'complete': '完成', 'unknown': '未知'}[event['status']]
            button = SemanticButton(f'{event["time"]} · {event["title"]} · {status}', self, event.get('accent', 'time'))
            self.group.addButton(button, index)
            self.buttons.append(button)
            self.flow.addWidget(button)
        self.detail: QLabel = plain_label('', self)
        self.flow.addWidget(self.detail)
        self.group.idClicked.connect(self._select)
        self.sync_state()
        self.apply_theme()

    def _select(self, index: int) -> None:
        self.detail.setText(self.events[index]['content'])
        self.commit({'selected': self.events[index]['id']})

    def sync_state(self) -> None:
        for index, event in enumerate(self.events):
            if event['id'] == self.state['selected']:
                self.buttons[index].setChecked(True)
                self.detail.setText(event['content'])
