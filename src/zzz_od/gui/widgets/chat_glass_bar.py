"""只在聊天操作层取样羽翼纹理。无需截屏、后台计时器或逐帧模糊。"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QImageReader,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QFrame, QWidget
from qfluentwidgets import isDarkTheme

from one_dragon.utils.os_utils import get_resource_path
from zzz_od.gui.widgets import remielle_visual_preferences as preferences
from zzz_od.gui.widgets.remielle_theme import skin_palette


@lru_cache(maxsize=1)
def _wing() -> QImage:
    """与主页使用同一块羽翼，先缩到小纹理，避免在输入框重复解码整张 CG。"""
    reader = QImageReader(get_resource_path('assets', 'ui', 'remielle', 'hero-light.jpg'))
    reader.setScaledSize(QSize(800, 420))
    image = reader.read()
    if image.isNull():
        return image
    texture = image.copy(456, 50, 192, 320).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    mask = QLinearGradient(4, 0, 88, 0)
    mask.setColorAt(0, Qt.GlobalColor.transparent)
    mask.setColorAt(1, Qt.GlobalColor.black)
    painter = QPainter(texture)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    painter.fillRect(texture.rect(), mask)
    painter.end()
    return texture


class ChatGlassBar(QFrame):
    """Qt 的局部材质。静态层只在尺寸或主题变化时重建，指针只影响细边缘。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self._layer = QPixmap()
        self._highlight = -1
        self.refresh_material()

    def refresh_material(self) -> None:
        self.solid = preferences.increase_contrast() or preferences.reduce_transparency()
        self.follows_pointer = not self.solid and not preferences.reduce_motion()
        self._highlight = -1
        self._layer = QPixmap()
        self.update()

    def event(self, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Show, QEvent.Type.ApplicationPaletteChange):
            self.refresh_material()
        elif event.type() in (QEvent.Type.HoverMove, QEvent.Type.HoverLeave) and self.follows_pointer:
            # 量化为 12px 一档，静止时没有重绘或轮询。
            position = -1 if event.type() == QEvent.Type.HoverLeave else round(event.position().x() / 12) * 12
            if position != self._highlight:
                self._highlight = position
                self.update()
        return super().event(event)

    def _build_layer(self) -> None:
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        palette = skin_palette()
        dark = isDarkTheme()
        ratio = self.devicePixelRatioF()
        self._layer = QPixmap(self.size() * ratio)
        self._layer.setDevicePixelRatio(ratio)
        self._layer.fill(Qt.GlobalColor.transparent)
        painter = QPainter(self._layer)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        lens = QPainterPath()
        lens.addRoundedRect(rect, 20, 20)
        base = QColor(palette.panel_top)
        if not self.solid:
            base.setAlpha(216)
        painter.fillPath(lens, base)
        if not self.solid:
            painter.save()
            painter.setClipPath(lens)
            source = _wing()
            if not source.isNull():
                # 同一张纹理在内面与曲边按不同倍率采样，边缘轻微压缩，正文不参与取样。
                target = QRectF(rect.right() - min(430, rect.width()), 0, min(430, rect.width()), rect.height())
                sample = QRectF(4, 52, 182, 126)
                painter.setOpacity(.09 if dark else .19)
                painter.drawImage(target, source, sample)
                inner = QPainterPath()
                inner.addRoundedRect(rect.adjusted(3, 3, -3, -3), 17, 17)
                painter.setClipPath(lens.subtracted(inner))
                painter.setOpacity(.15 if dark else .24)
                painter.drawImage(target.adjusted(-9, -6, 5, 6), source, sample)
            painter.restore()
            tint = QLinearGradient(rect.topLeft(), rect.topRight())
            tint.setColorAt(0, QColor(palette.panel_top))
            tint.setColorAt(.66, QColor(157, 136, 211, 24))
            tint.setColorAt(1, QColor(213, 152, 180, 28))
            painter.fillPath(lens, tint)
        painter.strokePath(lens, QPen(QColor(palette.edge), 1))
        if not self.solid:
            rim = QLinearGradient(rect.topLeft(), rect.bottomRight())
            rim.setColorAt(0, QColor(255, 255, 255, 90 if dark else 226))
            rim.setColorAt(.45, QColor(255, 255, 255, 5))
            rim.setColorAt(1, QColor(palette.violet))
            painter.setOpacity(.46)
            painter.strokePath(lens, QPen(rim, 1.2))
        painter.end()

    def paintEvent(self, event: QPaintEvent) -> None:
        if (self._layer.isNull() or self._layer.size() != self.size() * self.devicePixelRatioF()
                or self._layer.devicePixelRatio() != self.devicePixelRatioF()):
            self._build_layer()
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._layer)
        if self._highlight >= 0 and self.follows_pointer:
            x = self._highlight
            glint = QLinearGradient(x - 110, 0, x + 110, 0)
            glint.setColorAt(0, QColor(255, 255, 255, 0))
            glint.setColorAt(.5, QColor(skin_palette().violet).lighter(128))
            glint.setColorAt(1, QColor(255, 255, 255, 0))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(glint, 1.5))
            painter.setOpacity(.68)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 20, 20)
        painter.end()
