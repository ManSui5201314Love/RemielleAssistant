"""主窗口的低对比环境光与 CG 纹理；正文卡片保持清晰。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPaintEvent,
    QPixmap,
    QRadialGradient,
    QTransform,
)
from PySide6.QtWidgets import QWidget
from qfluentwidgets import isDarkTheme, qconfig, setCustomStyleSheet

from one_dragon.utils.os_utils import get_resource_path
from zzz_od.gui.widgets.remielle_theme import skin_palette, translucent

if TYPE_CHECKING:
    from one_dragon_qt.windows.window import PhosWindow


class RemielleBackground(QWidget):
    """缓存两张主题底图，随承载区域缩放，完全透传鼠标事件。"""

    def __init__(self, parent: QWidget, asset_dir: Path | None = None) -> None:
        super().__init__(parent)
        root = asset_dir or Path(get_resource_path('assets', 'ui', 'remielle'))
        self._covers: dict[bool, QPixmap] = {}
        for dark, name in ((False, 'hero-light.jpg'), (True, 'hero-dark.jpg')):
            cover = QPixmap(str(root / name))
            if not cover.isNull():
                # 避开发行方标志区域，并把人物放到右侧，左侧留给正文。
                cover = cover.copy(0, 0, int(cover.width() * 0.89), cover.height())
                cover = cover.transformed(QTransform().scale(-1, 1))
            self._covers[dark] = cover
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.lower()
        qconfig.themeChangedFinished.connect(self.update)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
        return super().eventFilter(watched, event)

    def paintEvent(self, event: QPaintEvent) -> None:
        dark = isDarkTheme()
        palette = skin_palette(dark)
        base = QColor(palette.canvas)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), base)
        cover = self._covers[dark]
        if cover.isNull():
            cover = self._covers[not dark]
        if not cover.isNull() and self.width() > 0 and self.height() > 0:
            scale = max(self.width() / cover.width(), self.height() / cover.height())
            source_w, source_h = self.width() / scale, self.height() / scale
            source = QRectF(cover.width() - source_w, (cover.height() - source_h) / 2, source_w, source_h)
            # 人物只在欢迎卡出现一次，背景保留极淡的原图色彩和纹理。
            painter.setOpacity(0.04 if dark else 0.025)
            painter.drawPixmap(QRectF(self.rect()), cover, source)
            painter.setOpacity(1)
        # 文字区域较厚，人物一侧较透；底部渐变避免长页面出现生硬接缝。
        veil = QLinearGradient(0, 0, self.width(), self.height() * 0.2)
        near, far = (225, 148) if dark else (218, 112)
        veil.setColorAt(0, QColor(base.red(), base.green(), base.blue(), near))
        veil.setColorAt(0.35, QColor(base.red(), base.green(), base.blue(), near - 22))
        veil.setColorAt(1, QColor(base.red(), base.green(), base.blue(), far))
        painter.fillRect(self.rect(), veil)
        fade = QLinearGradient(0, 0, 0, self.height())
        fade.setColorAt(0.45, QColor(base.red(), base.green(), base.blue(), 0))
        fade.setColorAt(1, QColor(base.red(), base.green(), base.blue(), 166 if dark else 176))
        painter.fillRect(self.rect(), fade)
        # 静态柔光与 CG 共用背景层，不给每张卡片重复加载图片或添加模糊特效。
        for x, y, tone, alpha in (
            (0.1, 0.06, 'rose', 12 if dark else 16),
            (0.88, 0.16, 'violet', 12 if dark else 16),
            (0.62, 0.95, 'aqua', 8 if dark else 9),
        ):
            glow = QRadialGradient(QPointF(self.width() * x, self.height() * y), self.width() * 0.66)
            color = getattr(palette, tone)
            glow.setColorAt(0, translucent(color, alpha))
            glow.setColorAt(1, translucent(color, 0))
            painter.fillRect(self.rect(), glow)
        painter.end()


def install_remielle_background(window: PhosWindow, asset_dir: Path | None = None) -> RemielleBackground:
    """仅修改产品窗口承载层，复用 Fluent 的主题与控件绘制。"""
    for target, selector in ((window.areaWidget, '#areaWidget'), (window.stackedWidget, '#StackedWidget')):
        style = f'{selector} {{ background: transparent; border: none; }}'
        setCustomStyleSheet(target, style, style)
    background = RemielleBackground(window.areaWidget, asset_dir)
    # 安装器的父窗口在构造途中已经显示，新增子控件需要显式显示。
    background.show()
    return background
