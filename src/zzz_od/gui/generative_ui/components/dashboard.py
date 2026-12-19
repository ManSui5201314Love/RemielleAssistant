"""账号和本地查询快照的数值、进度和小图表。"""
from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QLabel, QProgressBar, QVBoxLayout, QWidget

from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.generative_ui.components.chart import ChartCanvas
from zzz_od.gui.generative_ui.theme import ResponsiveGrid, plain_label, semantic_color
from zzz_od.gui.widgets.remielle_theme import skin_palette


class DashboardComponent(ComponentWidget):
    """未知指标不显示假零；数值始终保留工具来源与查询时间。"""

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(data, state, parent)
        self.values: list[QLabel] = []
        self.bars: list[QProgressBar] = []
        widgets = []
        for metric in data['props']['metrics']:
            item = QWidget(self)
            column = QVBoxLayout(item)
            column.setContentsMargins(0, 2, 12, 12)
            column.setSpacing(6)
            column.addWidget(plain_label(metric['label'], item, secondary=True))
            value = metric['value']
            label = plain_label('未知' if value is None else f'{value:g} {metric["unit"]}', item)
            font = label.font()
            font.setPointSizeF(21)
            font.setBold(True)
            label.setFont(font)
            label.setProperty('metricAccent', metric.get('accent', 'auto'))
            label.setProperty('metricLabel', metric['label'])
            self.values.append(label)
            column.addWidget(label)
            if 'maximum' in metric:
                bar = QProgressBar(item)
                bar.setRange(0, 1000)
                bar.setValue(0 if value is None else round(max(0, min(1, value / metric['maximum'])) * 1000))
                bar.setFixedHeight(5)
                bar.setTextVisible(False)
                bar.setAccessibleName(f'{metric["label"]}：未知' if value is None else f'{value:g} / {metric["maximum"]:g}')
                column.addWidget(bar)
                self.bars.append(bar)
            if metric.get('status'):
                column.addWidget(plain_label(metric['status'], item, secondary=True))
            widgets.append(item)
        self.flow.addWidget(ResponsiveGrid(widgets, self, minimum_column=170, maximum_columns=3))
        self.canvas: ChartCanvas | None = None
        if 'chart' in data['props']:
            chart = data['props']['chart']
            self.flow.addWidget(plain_label(f'{chart["scope"]} · 单位：{chart["unit"]}', self, secondary=True))
            self.canvas = ChartCanvas(chart, self)
            self.canvas.selected.connect(self._select)
            self.flow.addWidget(self.canvas)
        self.selection_label: QLabel = plain_label('', self, secondary=True)
        self.flow.addWidget(self.selection_label)
        self.sync_state()
        self.apply_theme()

    def _select(self, selection: list[int]) -> None:
        self.commit({'selected': selection})
        self.sync_state()

    def sync_state(self) -> None:
        if self.canvas is not None:
            self.canvas.selection = self.state.get('selected')
            if self.canvas.selection is not None:
                self.selection_label.setText(self.canvas.tooltip(*self.canvas.selection))
            self.canvas.update()

    def apply_theme(self) -> None:
        super().apply_theme()
        palette = skin_palette()
        for label in self.values:
            color = semantic_color(label.property('metricAccent'), label.property('metricLabel'))
            label.setStyleSheet(f'color: {color.name()}; background: transparent;')
        for bar in self.bars:
            bar.setStyleSheet(f'QProgressBar {{ background: {palette.hover}; border: none; border-radius: 2px; }} QProgressBar::chunk {{ background: {palette.aqua}; border-radius: 2px; }}')
        if self.canvas is not None:
            self.canvas.update()
