"""原生对比表格，未知值保留未知，不补造数值。"""
from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.widgets.remielle_theme import skin_palette


class ComparisonComponent(ComponentWidget):
    """单元格只展示纯文本，选择对象不会调用其他业务。"""

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(data, state, parent)
        props = data['props']
        self.table: QTableWidget = QTableWidget(len(props['rows']), len(props['objects']) + 1, self)
        self.table.setHorizontalHeaderLabels(['项目', *[item['label'] for item in props['objects']]])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setMinimumSectionSize(40)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True)
        self.table.setAccessibleName(data['title'])
        for row, item in enumerate(props['rows']):
            for column, value in enumerate([item['label'], *item['values']]):
                cell = QTableWidgetItem('未知' if value is None else str(value))
                cell.setToolTip(cell.text())
                self.table.setItem(row, column, cell)
        self.table.setMinimumWidth(0)
        self.table.setMinimumHeight(min(450, max(130, len(props['rows']) * 58 + 40)))
        self.flow.addWidget(self.table)
        self.table.cellClicked.connect(self._select)
        self.apply_theme()

    def _select(self, row: int, column: int) -> None:
        if column > 0:
            self.commit({'selected': self.data['props']['objects'][column - 1]['id']})

    def apply_theme(self) -> None:
        super().apply_theme()
        palette = skin_palette()
        self.table.setStyleSheet(f'QTableWidget {{ color: {palette.text}; background: transparent; border: none; gridline-color: {palette.edge}; selection-background-color: {palette.selected}; selection-color: {palette.text}; }} '
                                 f'QHeaderView::section {{ color: {palette.text}; background: {palette.hover}; border: none; padding: 10px 4px; }}')
        self.table.resizeRowsToContents()
