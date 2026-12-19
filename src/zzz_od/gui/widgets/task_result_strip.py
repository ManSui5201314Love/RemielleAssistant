"""运行页与对话回执共用的一行任务分布图。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from zzz_od.gui.generative_ui.theme import semantic_color

TASK_TONES = {
    'completed': 'success', 'succeeded': 'success', 'running': 'anomaly', 'accepted': 'anomaly',
    'partial': 'warning', 'blocked': 'warning', 'skipped': 'warning',
    'failed': 'danger', 'interrupted': 'danger', 'stopped': 'time', 'not_started': 'danger',
}


class TaskResultStrip(QWidget):
    """每段代表一项已记录的任务，未启用项不占进度，不猜测未运行的总数。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.states: list[str] = []
        self.setFixedHeight(6)
        self.setAccessibleName('已记录任务的状态分布')

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self.states:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        unit = self.width() / len(self.states)
        gap = min(4.0, unit / 4) if len(self.states) > 1 else 0.0
        for index, state in enumerate(self.states):
            color = semantic_color(TASK_TONES.get(state, 'neutral'))
            color.setAlpha(200)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(index * unit, 0, unit - gap, self.height()), 3, 3)
