"""CG 背景上的内容卡片，保持 Fluent 交互与足够的正文对比度。"""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget
from qfluentwidgets import SimpleCardWidget, isDarkTheme, qconfig

from zzz_od.gui.widgets.remielle_theme import SkinTone, skin_palette, translucent


class RemielleCard(SimpleCardWidget):
    """渐变面板与细高光；密集正文保持遮挡，欢迎区透出同一张底图。"""

    def __init__(self, parent: QWidget | None = None, *, hero: bool = False,
                 tone: SkinTone | None = None) -> None:
        self._hero: bool = hero
        self._tone: SkinTone | None = tone
        super().__init__(parent)
        self.setBorderRadius(16 if hero else 12)
        qconfig.themeChangedFinished.connect(self.update)

    def _normalBackgroundColor(self) -> QColor:
        return QColor(skin_palette().panel_top)

    def paintEvent(self, event: QPaintEvent) -> None:
        palette = skin_palette()
        dark = isDarkTheme()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        radius = self.borderRadius
        fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self._hero:
            fill.setColorAt(0, translucent(palette.hero_top, 224 if dark else 232))
            fill.setColorAt(1, translucent(palette.hero_bottom, 142 if dark else 154))
        else:
            fill.setColorAt(0, translucent(palette.panel_top, 246))
            fill.setColorAt(1, translucent(palette.panel_bottom, 235))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, radius, radius)
        if self._tone:
            tint = QLinearGradient(rect.topRight(), rect.bottomLeft())
            color = getattr(palette, self._tone)
            tint.setColorAt(0, translucent(color, 42 if dark else 34))
            tint.setColorAt(1, translucent(color, 0))
            painter.setBrush(tint)
            painter.drawRoundedRect(rect, radius, radius)
        edge = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        edge.setColorAt(0, QColor(255, 255, 255, 74 if dark else 235))
        edge.setColorAt(0.35, translucent(palette.edge, 112 if dark else 150))
        edge.setColorAt(1, translucent(palette.edge, 70 if dark else 100))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(edge, 1))
        painter.drawRoundedRect(rect, radius, radius)
