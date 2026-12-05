"""正文中的语义色块切换，只更新局部说明。"""
from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QButtonGroup, QLabel, QWidget

from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.generative_ui.theme import ResponsiveGrid, SemanticButton, plain_label


class TabsComponent(ComponentWidget):
    """点选无需模型调用；同步时保留控件、焦点和阅读位置。"""

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(data, state, parent)
        self.items: list[dict[str, Any]] = data['props']['items']
        self.group: QButtonGroup = QButtonGroup(self)
        self.buttons: list[SemanticButton] = []
        for index, item in enumerate(self.items):
            button = SemanticButton(item['label'], self, item.get('accent', 'auto'))
            self.group.addButton(button, index)
            self.buttons.append(button)
        self.grid: ResponsiveGrid = ResponsiveGrid(self.buttons, self, minimum_column=155, maximum_columns=4)
        self.flow.addWidget(self.grid)
        self.detail: QLabel = plain_label('', self)
        self.detail.setTextInteractionFlags(self.detail.textInteractionFlags() | self.detail.textInteractionFlags().TextSelectableByMouse)
        self.flow.addWidget(self.detail)
        self.group.idClicked.connect(self._select)
        self.sync_state()
        self.apply_theme()

    def _select(self, index: int) -> None:
        self.detail.setText(self.items[index]['content'])
        self.commit({'selected': self.items[index]['id']})

    def sync_state(self) -> None:
        for index, item in enumerate(self.items):
            if item['id'] == self.state['selected']:
                self.buttons[index].setChecked(True)
                self.detail.setText(item['content'])
