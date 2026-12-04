"""统一内容卡片；欢迎区域使用柔和渐变和轨道装饰。"""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QWidget
from qfluentwidgets import SimpleCardWidget, isDarkTheme, qconfig

from zzz_od.gui.widgets.remielle_theme import SkinTone, skin_palette, translucent


class RemielleCard(SimpleCardWidget):
    """普通卡保持中性底色；主题色集中在标题、图标和欢迎区。"""

    def __init__(self, parent: QWidget | None = None, *, hero: bool = False,
                 tone: SkinTone | None = None) -> None:
        self._hero: bool = hero
        self._tone: SkinTone | None = tone
        super().__init__(parent)
        self.setBorderRadius(14 if hero else 12)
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
            fill.setColorAt(0, QColor(palette.hero_top))
            fill.setColorAt(1, QColor(palette.hero_bottom))
        else:
            fill.setColorAt(0, QColor(palette.panel_top))
            fill.setColorAt(1, QColor(palette.panel_top))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, radius, radius)
        if self._tone:
            tint = QLinearGradient(rect.topRight(), rect.bottomLeft())
            color = getattr(palette, self._tone)
            tint.setColorAt(0, translucent(color, 10 if dark else 6))
            tint.setColorAt(1, translucent(color, 0))
            painter.setBrush(tint)
            painter.drawRoundedRect(rect, radius, radius)
        if self._hero:
            clip = QPainterPath()
            clip.addRoundedRect(rect, radius, radius)
            painter.save()
            painter.setClipPath(clip)
            painter.translate(self.width() - 120, self.height() / 2)
            painter.rotate(-24)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(translucent(palette.violet, 32 if dark else 30), 1))
            painter.drawEllipse(QRectF(-190, -92, 400, 184))
            painter.rotate(70)
            painter.setPen(QPen(translucent(palette.rose, 35), 1, Qt.PenStyle.DashLine))
            painter.drawEllipse(QRectF(-140, -88, 280, 176))
            painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(palette.edge), 1))
        painter.drawRoundedRect(rect, radius, radius)
