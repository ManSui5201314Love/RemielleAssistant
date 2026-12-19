"""QPainter 原生图表，不加载网页、不联网、不把未知值当成零。"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QLabel, QToolTip, QWidget

from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.generative_ui.theme import ResponsiveGrid, plain_label, semantic_color
from zzz_od.gui.widgets.remielle_theme import skin_palette


@dataclass(slots=True)
class ChartHit:
    """只保存有限数据点对应的命中区域。"""
    series: int
    index: int
    path: QPainterPath


class ChartCanvas(QWidget):
    """柱、线、饼、环与横条共用数据与键盘选择，无脚本渲染。"""

    selected = Signal(object)

    def __init__(self, props: dict[str, Any], parent: QWidget) -> None:
        super().__init__(parent)
        self.props: dict[str, Any] = props
        self.selection: list[int] | None = None
        self.hits: list[ChartHit] = []
        height = max(260, len(props['labels']) * (22 + 10 * len(props['series'])) + 60) if props['kind'] == 'hbar' else 290
        self.setMinimumHeight(height)
        self.setMinimumWidth(0)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName('交互数据图表；方向键选择数据点')
        self.setAccessibleDescription('；'.join(f'{row["name"]}：' + ', '.join(
            f'{label} {"未知" if value is None else value}' for label, value in zip(props['labels'], row['values'], strict=True)) for row in props['series']))

    def color(self, series: int, index: int = 0) -> QColor:
        row = self.props['series'][series]
        label = self.props['labels'][index] if self.props['kind'] in {'pie', 'donut'} else row['name']
        return semantic_color('auto' if self.props['kind'] in {'pie', 'donut'} else row.get('accent', 'auto'), label)

    def _hit(self, series: int, index: int, path: QPainterPath) -> None:
        self.hits.append(ChartHit(series, index, path))

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = painter.font()
        font.setPointSizeF(10.5)
        painter.setFont(font)
        self.hits = []
        values = [value for row in self.props['series'] for value in row['values'] if value is not None]
        if not values:
            painter.setPen(QColor(skin_palette().muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, '暂无可绘制的数据 · 未知值不会按零计算')
        elif self.props['kind'] in {'pie', 'donut'}:
            self._pie(painter, values)
        else:
            self._cartesian(painter, values)
        if self.hasFocus():
            painter.setPen(QPen(QColor(skin_palette().violet), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)

    def _pie(self, painter: QPainter, values: list[float]) -> None:
        total = sum(values)
        if total <= 0:
            painter.setPen(QColor(skin_palette().muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, '数值合计为零，无法显示占比')
            return
        diameter = min(self.height() - 32, self.width() - 32)
        rect = QRectF((self.width() - diameter) / 2, 12, diameter, diameter)
        angle = 90.0
        for index, value in enumerate(self.props['series'][0]['values']):
            if value is None or value == 0:
                continue
            span = -value / total * 360
            path = QPainterPath()
            path.moveTo(rect.center())
            path.arcTo(rect, angle, span)
            path.closeSubpath()
            color = self.color(0, index)
            color.setAlpha(210 if self.selection == [0, index] else 145)
            painter.setBrush(color)
            painter.setPen(QPen(QColor(skin_palette().canvas), 2))
            painter.drawPath(path)
            self._hit(0, index, path)
            middle = math.radians(angle + span / 2)
            center = rect.center() + QPointF(math.cos(middle) * diameter * 0.36, -math.sin(middle) * diameter * 0.36)
            if abs(span) > 25:
                painter.setPen(QColor(skin_palette().text))
                painter.drawText(QRectF(center.x() - 34, center.y() - 12, 68, 24), Qt.AlignmentFlag.AlignCenter, f'{value:g}')
            angle += span
        if self.props['kind'] == 'donut':
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(skin_palette().canvas))
            painter.drawEllipse(rect.adjusted(diameter * .29, diameter * .29, -diameter * .29, -diameter * .29))
            painter.setPen(QColor(skin_palette().text))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f'{total:g}\n{self.props["unit"]}')

    def _cartesian(self, painter: QPainter, values: list[float]) -> None:
        horizontal = self.props['kind'] == 'hbar'
        area = QRectF(105 if horizontal else 56, 20, max(60, self.width() - (130 if horizontal else 76)), self.height() - 66)
        low, high = min(0, min(values)), max(0, max(values))
        if low == high:
            high = low + 1
        span = high - low
        labels, rows = self.props['labels'], self.props['series']
        count = len(labels)
        palette = skin_palette()
        painter.setPen(QPen(QColor(palette.edge), 1))
        for tick in range(5):
            fraction = tick / 4
            value = low + span * fraction
            if horizontal:
                position = area.left() + area.width() * fraction
                painter.drawLine(QPointF(position, area.top()), QPointF(position, area.bottom()))
                box = QRectF(position - 30, area.bottom() + 6, 60, 24)
            else:
                position = area.bottom() - area.height() * fraction
                painter.drawLine(QPointF(area.left(), position), QPointF(area.right(), position))
                box = QRectF(0, position - 12, 48, 24)
            painter.setPen(QColor(palette.muted))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, f'{value:g}')
            painter.setPen(QPen(QColor(palette.edge), 1))
        step = (area.height() if horizontal else area.width()) / count
        for index, label in enumerate(labels):
            painter.setPen(QColor(palette.muted))
            clipped = painter.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, 96 if horizontal else max(20, round(step - 4)))
            if horizontal:
                box = QRectF(0, area.top() + step * index, 96, step)
            else:
                box = QRectF(area.left() + step * index, area.bottom() + 6, step, 30)
            if horizontal or count <= 16 or index % math.ceil(count / 12) == 0:
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, clipped)
        for series, row in enumerate(rows):
            color = self.color(series)
            line = QPainterPath()
            connected = False
            for index, value in enumerate(row['values']):
                if value is None:
                    connected = False
                    continue
                zero = (0 - low) / span
                fraction = (value - low) / span
                if horizontal:
                    thickness = step * .7 / len(rows)
                    start = area.left() + zero * area.width()
                    stop = area.left() + fraction * area.width()
                    rect = QRectF(min(start, stop), area.top() + step * index + step * .15 + thickness * series,
                                  max(2, abs(stop - start)), max(3, thickness - 2))
                    center = rect.center()
                else:
                    center = QPointF(area.left() + step * (index + .5), area.bottom() - fraction * area.height())
                    thickness = step * .7 / len(rows)
                    baseline = area.bottom() - zero * area.height()
                    rect = QRectF(area.left() + step * index + step * .15 + thickness * series,
                                  min(center.y(), baseline), max(2, thickness - 2), max(2, abs(center.y() - baseline)))
                selected = self.selection == [series, index]
                painter.setPen(QPen(color, 3 if selected else 1))
                fill = QColor(color)
                fill.setAlpha(190 if selected else 115)
                painter.setBrush(fill)
                hit = QPainterPath()
                if self.props['kind'] == 'line':
                    line.lineTo(center) if connected else line.moveTo(center)
                    connected = True
                    painter.drawEllipse(center, 4 if selected else 3, 4 if selected else 3)
                    hit.addEllipse(center, 9, 9)
                else:
                    painter.drawRoundedRect(rect, 2, 2)
                    hit.addRect(rect.adjusted(-2, -2, 2, 2))
                self._hit(series, index, hit)
                if count <= 10 or selected:
                    painter.setPen(QColor(palette.text))
                    label_box = QRectF(rect.right() + 3, center.y() - 12, 80, 24) if horizontal else QRectF(center.x() - 35, min(center.y(), rect.top()) - 24, 70, 24)
                    painter.drawText(label_box, Qt.AlignmentFlag.AlignLeft if horizontal else Qt.AlignmentFlag.AlignCenter, f'{value:g}')
            if self.props['kind'] == 'line':
                painter.setPen(QPen(color, 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(line)

    def tooltip(self, series: int, index: int) -> str:
        value = self.props['series'][series]['values'][index]
        return f'{self.props["labels"][index]} · {self.props["series"][series]["name"]}：{"未知" if value is None else f"{value:g}"} {self.props["unit"]}'

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        match = next((hit for hit in reversed(self.hits) if hit.path.contains(event.position())), None)
        if match:
            QToolTip.showText(event.globalPosition().toPoint(), self.tooltip(match.series, match.index), self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        match = next((hit for hit in reversed(self.hits) if hit.path.contains(event.position())), None)
        if match and event.button() == Qt.MouseButton.LeftButton:
            self.selection = [match.series, match.index]
            self.selected.emit(self.selection)
            self.update()
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in {Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down}:
            series, index = self.selection or [0, 0]
            if event.key() in {Qt.Key.Key_Left, Qt.Key.Key_Right}:
                index = (index + (1 if event.key() == Qt.Key.Key_Right else -1)) % len(self.props['labels'])
            else:
                series = (series + (1 if event.key() == Qt.Key.Key_Down else -1)) % len(self.props['series'])
            self.selection = [series, index]
            self.selected.emit(self.selection)
            self.update()
            event.accept()
        else:
            super().keyPressEvent(event)


class ChartComponent(ComponentWidget):
    """图例、数值和数据点选择共享同一有限快照。"""

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(data, state, parent)
        props = data['props']
        self.flow.addWidget(plain_label(f'{props["scope"]} · 单位：{props["unit"] or "无量纲"}', self, secondary=True))
        labels = props['labels'] if props['kind'] in {'pie', 'donut'} else [row['name'] for row in props['series']]
        legend = []
        for index, label in enumerate(labels):
            widget = plain_label('●  ' + label, self)
            color = semantic_color('auto', label)
            widget.setStyleSheet(f'color: {color.name()}; background: transparent;')
            widget.setProperty('legendLabel', label)
            widget.setProperty('legendSeries', 0 if props['kind'] in {'pie', 'donut'} else index)
            widget.setProperty('legendIndex', index if props['kind'] in {'pie', 'donut'} else 0)
            legend.append(widget)
        self.flow.addWidget(ResponsiveGrid(legend, self, minimum_column=130, maximum_columns=4))
        self.canvas: ChartCanvas = ChartCanvas(props, self)
        self.flow.addWidget(self.canvas)
        self.selection_label: QLabel = plain_label('点选数据或用方向键查看数值', self, secondary=True)
        self.flow.addWidget(self.selection_label)
        self.canvas.selected.connect(self._select)
        self.sync_state()
        self.apply_theme()

    def _select(self, selected: list[int]) -> None:
        self.commit({'selected': selected})
        self.sync_state()

    def sync_state(self) -> None:
        self.canvas.selection = self.state.get('selected')
        if self.canvas.selection is not None:
            self.selection_label.setText(self.canvas.tooltip(*self.canvas.selection))
        self.canvas.update()

    def apply_theme(self) -> None:
        super().apply_theme()
        for label in self.findChildren(QLabel):
            if label.property('legendLabel'):
                color = self.canvas.color(label.property('legendSeries'), label.property('legendIndex'))
                label.setStyleSheet(f'color: {color.name()}; background: transparent;')
        self.canvas.update()
