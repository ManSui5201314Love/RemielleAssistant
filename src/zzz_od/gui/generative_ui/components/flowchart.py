"""有限节点和条件边的原生流程讲解，点击节点不启动任务。"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QLabel,
    QSizePolicy,
    QToolTip,
    QWidget,
)

from zzz_od.gui.generative_ui.components.base import ComponentWidget
from zzz_od.gui.generative_ui.theme import SemanticButton, plain_label
from zzz_od.gui.widgets.remielle_theme import skin_palette


@dataclass(slots=True)
class FlowConnection:
    """线条与条件文字共用命中区域，悬停可阅读未截断的条件。"""

    path: QPainterPath
    tail: QPointF
    stop: QPointF
    label_rect: QRectF
    label: str


class FlowCanvas(QWidget):
    """按连接关系排列分支；条件文字只放在节点之间的空隙。"""

    def __init__(self, buttons: list[SemanticButton], edges: list[dict[str, str]],
                 identities: list[str], parent: QWidget, *, vertical: bool) -> None:
        super().__init__(parent)
        self.edges: list[dict[str, str]] = edges
        self.nodes: dict[str, SemanticButton] = dict(zip(identities, buttons, strict=True))
        self.vertical: bool = vertical
        self.connections: list[FlowConnection] = []
        self.grid: QGridLayout = QGridLayout(self)
        self.grid.setContentsMargins(8, 6, 8, 6)
        self.grid.setVerticalSpacing(70)
        self.grid.setHorizontalSpacing(140)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMouseTracking(True)
        self.levels: dict[str, int] = self._levels(identities)
        self._horizontal: bool = False
        self._layout_key: tuple[bool, int] | None = None
        relationships = '\n'.join(f'{self.nodes[edge["from"]].label} → {self.nodes[edge["to"]].label}：{edge.get("label", "")}' for edge in edges)
        self.setToolTip(relationships)
        self.setAccessibleDescription(relationships)
        self._arrange()

    def _levels(self, identities: list[str]) -> dict[str, int]:
        counts = dict.fromkeys(identities, 0)
        for edge in self.edges:
            counts[edge['to']] += 1
        pending = deque(identity for identity in identities if counts[identity] == 0)
        levels = dict.fromkeys(pending, 0)
        while pending:
            identity = pending.popleft()
            for edge in self.edges:
                if edge['from'] == identity:
                    levels[edge['to']] = max(levels.get(edge['to'], 0), levels[identity] + 1)
                    counts[edge['to']] -= 1
                    if counts[edge['to']] == 0:
                        pending.append(edge['to'])
        # 有循环的讲解仍可显示，回边从外侧连接，不执行或展开循环。
        last = max(levels.values(), default=-1) + 1
        for identity in identities:
            if identity not in levels:
                levels[identity] = last
                last += 1
        return levels

    def _arrange(self) -> None:
        groups: dict[int, list[str]] = {}
        for identity, level in self.levels.items():
            groups.setdefault(level, []).append(identity)
        horizontal = not self.vertical and len(groups) <= 3 and self.width() >= len(groups) * 145 + (len(groups) - 1) * 140 + 16
        columns = 1 if horizontal else min(3, max(1, (self.width() - 16) // 140))
        if self._layout_key == (horizontal, columns):
            return
        self._layout_key, self._horizontal = (horizontal, columns), horizontal
        while self.grid.count():
            self.grid.takeAt(0)
        for index in range(64):
            self.grid.setColumnStretch(index, 0)
            self.grid.setRowStretch(index, 0)
        self.grid.setHorizontalSpacing(140 if horizontal else 20)
        row = 0
        maximum_rows = max(map(len, groups.values()))
        for level, identities in enumerate(groups[key] for key in sorted(groups)):
            for index, identity in enumerate(identities):
                if horizontal:
                    span = maximum_rows if len(identities) == 1 else 1
                    self.grid.addWidget(self.nodes[identity], index, level, span, 1, Qt.AlignmentFlag.AlignVCenter)
                    self.grid.setColumnStretch(level, 1)
                elif len(identities) == 1:
                    self.grid.addWidget(self.nodes[identity], row, 0, 1, columns, Qt.AlignmentFlag.AlignHCenter)
                else:
                    local_row, column = divmod(index, columns)
                    self.grid.addWidget(self.nodes[identity], row + local_row, column)
            if not horizontal:
                row += math.ceil(len(identities) / columns)
        if not horizontal:
            for index in range(columns):
                self.grid.setColumnStretch(index, 1)
        self.updateGeometry()
        self.update()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange()

    def _connection(self, edge: dict[str, str], boxes: dict[str, QRectF]) -> FlowConnection:
        first, second = boxes[edge['from']], boxes[edge['to']]
        if self._horizontal:
            start = QPointF(first.right(), first.center().y())
            stop = QPointF(second.left(), second.center().y())
            middle = (start.x() + stop.x()) / 2
            points = [start, QPointF(middle, start.y()), QPointF(middle, stop.y()), stop]
            label = QRectF(middle + 4, stop.y() - 23, max(0, stop.x() - middle - 8), 20)
        else:
            start = QPointF(first.center().x(), first.bottom())
            stop = QPointF(second.center().x(), second.top())
            middle = (start.y() + stop.y()) / 2
            if stop.y() - start.y() > 110 or stop.y() <= start.y():
                lane = self.width() - 4 if stop.x() >= self.width() / 2 else 4
                points = [start, QPointF(start.x(), start.y() + 24), QPointF(lane, start.y() + 24),
                          QPointF(lane, stop.y() - 24), QPointF(stop.x(), stop.y() - 24), stop]
                middle = stop.y() - 24
            else:
                points = [start, QPointF(start.x(), middle), QPointF(stop.x(), middle), stop]
            label = QRectF(stop.x() - 62, middle - 22, 124, 20)
        if any(label.intersects(box) for box in boxes.values()) or any(label.intersects(item.label_rect) for item in self.connections):
            label = QRectF()
        path = QPainterPath(points[0])
        for point in points[1:]:
            path.lineTo(point)
        return FlowConnection(path, points[-2], stop, label, edge.get('label', ''))

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = skin_palette()
        font = painter.font()
        font.setPointSizeF(10.5)
        painter.setFont(font)
        boxes = {identity: QRectF(QPointF(button.mapTo(self, QPoint(0, 0))), button.size()) for identity, button in self.nodes.items()}
        self.connections = []
        for edge in self.edges:
            connection = self._connection(edge, boxes)
            self.connections.append(connection)
            painter.setPen(QPen(QColor(palette.muted), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(connection.path)
            stop = connection.stop
            angle = math.atan2(stop.y() - connection.tail.y(), stop.x() - connection.tail.x())
            painter.setBrush(QColor(palette.muted))
            painter.drawPolygon(QPolygonF([stop, QPointF(stop.x() - 7 * math.cos(angle - 0.4), stop.y() - 7 * math.sin(angle - 0.4)),
                                          QPointF(stop.x() - 7 * math.cos(angle + 0.4), stop.y() - 7 * math.sin(angle + 0.4))]))
            if connection.label and not connection.label_rect.isEmpty():
                text = painter.fontMetrics().elidedText(connection.label, Qt.TextElideMode.ElideRight, round(connection.label_rect.width()))
                painter.fillRect(connection.label_rect, QColor(palette.canvas))
                painter.drawText(connection.label_rect, Qt.AlignmentFlag.AlignCenter, text)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        match = next((connection for connection in self.connections if connection.label_rect.contains(event.position())), None)
        if match and match.label:
            QToolTip.showText(event.globalPosition().toPoint(), match.label, self)
        super().mouseMoveEvent(event)


class FlowchartComponent(ComponentWidget):
    """节点详情是普通文字，连接关系来自已校验引用。"""

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(data, state, parent)
        self.nodes: list[dict[str, Any]] = data['props']['nodes']
        self.buttons: list[SemanticButton] = [SemanticButton(item['label'], self, item.get('accent', 'auto')) for item in self.nodes]
        self.group: QButtonGroup = QButtonGroup(self)
        for index, button in enumerate(self.buttons):
            self.group.addButton(button, index)
        self.canvas: FlowCanvas = FlowCanvas(self.buttons, data['props']['edges'], [item['id'] for item in self.nodes],
                                             self, vertical=data['props']['direction'] == 'vertical')
        self.flow.addWidget(self.canvas)
        self.detail: QLabel = plain_label('', self)
        self.flow.addWidget(self.detail)
        self.group.idClicked.connect(self._select)
        self.sync_state()
        self.apply_theme()

    def _select(self, index: int) -> None:
        self.detail.setText(self.nodes[index]['content'])
        self.commit({'selected': self.nodes[index]['id']})

    def sync_state(self) -> None:
        for index, node in enumerate(self.nodes):
            if node['id'] == self.state['selected']:
                self.buttons[index].setChecked(True)
                self.detail.setText(node['content'])

    def apply_theme(self) -> None:
        super().apply_theme()
        self.canvas.update()
