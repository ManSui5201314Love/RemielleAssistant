"""实色内容表面；角色纹理只出现在欢迎区域。"""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QWidget
from qfluentwidgets import SimpleCardWidget, isDarkTheme, qconfig

from one_dragon.utils.os_utils import get_resource_path
from zzz_od.gui.widgets.remielle_theme import SkinTone, skin_palette
from zzz_od.gui.widgets.remielle_visual_preferences import increase_contrast


class RemielleCard(SimpleCardWidget):
    """普通卡保持中性底色；主题色集中在标题、图标和欢迎区。"""

    def __init__(self, parent: QWidget | None = None, *, hero: bool = False,
                 tone: SkinTone | None = None) -> None:
        self._hero: bool = hero
        self._tone: SkinTone | None = tone
        self._wing: QPixmap = QPixmap()
        if hero:
            cover = QPixmap(get_resource_path('assets', 'ui', 'remielle', 'hero-light.jpg'))
            if not cover.isNull():
                # 只取 CG 右侧羽翼，不重复人物，也不把发行方标志放进界面。
                self._wing = cover.copy(round(cover.width() * .57), round(cover.height() * .12),
                                        round(cover.width() * .24), round(cover.height() * .85))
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
            fill.setColorAt(0, QColor(palette.hero_top))
            fill.setColorAt(1, QColor(palette.hero_bottom))
        else:
            fill.setColorAt(0, QColor(palette.panel_top))
            fill.setColorAt(1, QColor(palette.panel_top))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, radius, radius)
        if self._hero and not self._wing.isNull() and not increase_contrast():
            clip = QPainterPath()
            clip.addRoundedRect(rect, radius, radius)
            painter.save()
            painter.setClipPath(clip)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            target = QRectF(max(0, self.width() - 280), 0, 280, self.height())
            painter.setOpacity(.08 if dark else .16)
            painter.drawPixmap(target, self._wing, QRectF(self._wing.rect()))
            painter.setOpacity(1)
            veil = QLinearGradient(target.topLeft(), target.topRight())
            veil.setColorAt(0, QColor(palette.hero_bottom))
            transparent = QColor(palette.hero_bottom)
            transparent.setAlpha(0)
            veil.setColorAt(1, transparent)
            painter.fillRect(target, veil)
            painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(palette.edge), 1))
        painter.drawRoundedRect(rect, radius, radius)
