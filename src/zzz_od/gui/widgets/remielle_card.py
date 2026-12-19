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
from zzz_od.gui.widgets.remielle_theme import SkinTone, ribbon_gradient, skin_palette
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
                mask = QLinearGradient(0, 0, self._wing.width(), 0)
                mask.setColorAt(0, Qt.GlobalColor.transparent)
                mask.setColorAt(.87, Qt.GlobalColor.black)
                painter = QPainter(self._wing)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                painter.fillRect(self._wing.rect(), mask)
                painter.end()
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
            painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(palette.edge), 1))
        painter.drawRoundedRect(rect, radius, radius)


class RemielleStage(QWidget):
    """首页横幅只缓存当前窗口的底图，文字、按钮和焦点均由 Qt 布局管理。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._cache_key = None
        self._phase = 0.
        self._model = QPixmap()
        self._background = QPixmap()
        self._cover = QPixmap()
        self._cover_theme = None
        qconfig.themeChangedFinished.connect(self.update)

    def _ribbon_area(self) -> QRectF:
        # 与 CG 右侧取景区衔接，人物五官和模型不参与逐帧重绘。
        width = max(350, self.width() * .4) + self.width() * .145 if self.width() >= 620 else self.width()
        return QRectF(1, 1, width, self.height() - 2)

    def set_phase(self, phase: float) -> None:
        self._phase = phase
        self.update(self._ribbon_area().toAlignedRect())

    def set_model(self, image: QPixmap) -> None:
        self._model = image
        self._cache_key = None
        self.update()

    def _render(self, dark: bool, contrast: bool, ratio: float) -> QPixmap:
        palette = skin_palette(dark)
        width, height = self.width(), self.height()
        surface = QPixmap(round(width * ratio), round(height * ratio))
        surface.setDevicePixelRatio(ratio)
        surface.fill(Qt.GlobalColor.transparent)
        painter = QPainter(surface)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 18, 18)
        painter.setClipPath(clip)
        base = QColor(palette.hero_top)
        painter.fillRect(rect, base)
        if not self._model.isNull() and width >= 620 and not contrast:
            wash = QLinearGradient(rect.topLeft(), rect.topRight())
            wash.setColorAt(.36, base)
            wash.setColorAt(.94, QColor(palette.hero_bottom))
            painter.fillRect(rect, wash)
            side = height * 1.28
            frame = QRectF(width * .744 - side / 2, 0, side, side)
            painter.drawPixmap(frame, self._model, QRectF(self._model.rect()))
        elif width >= 620 and not contrast:
            if dark != self._cover_theme:
                name = 'hero-dark.jpg' if dark else 'hero-light.jpg'
                self._cover = QPixmap(get_resource_path('assets', 'ui', 'remielle', name))
                self._cover_theme = dark
            if not self._cover.isNull():
                # 以眼睛为取景基准，等比缩放。文字和控件一侧始终保留实色底。
                cut = max(350, width * .40)
                cw, ch = self._cover.width(), self._cover.height()
                scale = max((width - cut) / (.85 * cw), height / ch)
                src_w, src_h = (width - cut) / scale, height / scale
                y = max(0., min(ch - src_h, ch * .375 - src_h * .47))
                target = QRectF(cut, 0, width - cut, height)
                painter.drawPixmap(target, self._cover, QRectF(0, y, src_w, src_h))
                veil = QLinearGradient(target.topLeft(), target.topRight())
                veil.setColorAt(.016, base)
                faded = QColor(base)
                faded.setAlpha(36 if dark else 0)
                veil.setColorAt(.32, faded)
                faded.setAlpha(90 if dark else 14)
                veil.setColorAt(1, faded)
                painter.fillRect(target.adjusted(-1, 0, 0, 0), veil)
        painter.setClipping(False)
        painter.setPen(QPen(QColor(palette.edge), 1))
        painter.drawPath(clip)
        painter.end()
        return surface

    def paintEvent(self, event: QPaintEvent) -> None:
        key = (self.size(), isDarkTheme(), increase_contrast(), self.devicePixelRatioF())
        if key != self._cache_key:
            self._background = self._render(*key[1:])
            self._cache_key = key
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._background)
        if key[2]:
            return
        area = self._ribbon_area()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 17, 17)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(clip)
        painter.fillRect(area, ribbon_gradient(area, self._phase, feather=self.width() >= 620))
