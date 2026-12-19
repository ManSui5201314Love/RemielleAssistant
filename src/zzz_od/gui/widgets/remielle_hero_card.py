"""首页欢迎卡的官方壁纸底图：浅色主题用彩色 CG，深色主题用灰白 CG。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPaintEvent, QPixmap
from PySide6.QtWidgets import QWidget
from qfluentwidgets import SimpleCardWidget, isDarkTheme, qconfig

from one_dragon.utils.os_utils import get_work_dir

ASSET_DIR = 'assets/ui/remielle'
# 官方壁纸右上角印着发行方 Logo，取源图时避开这一段。
SOURCE_VISIBLE_RATIO = 0.89
# 左侧压一层主题色，标题和正文才读得清；右侧留出来给人物。
# 文字占到一半左右，所以前半段保持实心，过界之后才快速透出壁纸。
# 壁纸整体压淡，只当氛围：主角是右边的看板娘，立绘不能跟它抢。
# 左侧再压重一点，保证标题和正文的对比度。
MASK_NEAR, MASK_FAR = 214, 172
MASK_NEAR_LIGHT, MASK_FAR_LIGHT = 212, 170
MASK_HOLD, MASK_STOP = 0.42, 0.92
# 原图人物在左侧，和标题抢位置；水平镜像后换到右边。
SOURCE_SHIFT = 0


class RemielleHeroCard(SimpleCardWidget):
    """带官方壁纸的欢迎卡。壁纸自己绘制，主题切换时立刻换图。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = Path(get_work_dir()) / ASSET_DIR
        self._light: QPixmap = QPixmap(str(root / 'hero-light.jpg'))
        self._dark: QPixmap = QPixmap(str(root / 'hero-dark.jpg'))
        qconfig.themeChangedFinished.connect(self._on_theme_changed)

    def _on_theme_changed(self) -> None:
        self.update()

    def _cover(self) -> QPixmap:
        dark = isDarkTheme()
        chosen = self._dark if dark else self._light
        if chosen.isNull():
            chosen = self._light if dark else self._dark
        return chosen

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        pixmap = self._cover()
        if pixmap.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        radius = self.borderRadius
        target = QRectF(self.rect().adjusted(1, 1, -1, -1))
        path = QPainterPath()
        path.addRoundedRect(target, radius, radius)
        painter.setClipPath(path)

        source = QRectF(0, 0, pixmap.width() * SOURCE_VISIBLE_RATIO, pixmap.height())
        scale = max(target.width() / source.width(), target.height() / source.height())
        draw_w, draw_h = source.width() * scale, source.height() * scale
        # 原图人物在左侧，正好和标题抢位置。水平镜像后人物落到右边，
        # 左侧只剩翅膀，文字区就干净了。
        origin = QRectF(target.left() - SOURCE_SHIFT, target.top() + (target.height() - draw_h) / 2,
                        draw_w, draw_h)
        painter.save()
        painter.translate(target.left() + target.right(), 0)
        painter.scale(-1, 1)
        painter.drawPixmap(origin, pixmap, source)
        painter.restore()

        dark = isDarkTheme()
        base = QColor(32, 32, 32) if dark else QColor(255, 255, 255)
        near = MASK_NEAR if dark else MASK_NEAR_LIGHT
        far = MASK_FAR if dark else MASK_FAR_LIGHT
        gradient = QLinearGradient(target.left(), 0, target.right(), 0)
        solid = QColor(base.red(), base.green(), base.blue(), near)
        faded = QColor(base.red(), base.green(), base.blue(), far)
        gradient.setColorAt(0.0, solid)
        gradient.setColorAt(MASK_HOLD, solid)
        gradient.setColorAt(MASK_STOP, faded)
        gradient.setColorAt(1.0, faded)
        painter.fillPath(path, gradient)
        # 壁纸盖掉了卡片原本的边框，补一圈，hero 和下面的卡片才分得开。
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QColor(0, 0, 0, 48) if dark else QColor(0, 0, 0, 14))
        painter.drawPath(path)
        painter.end()
