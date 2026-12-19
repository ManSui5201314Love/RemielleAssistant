"""主窗口与首页共用一个渐变时钟，正文区域保持静止。"""

from __future__ import annotations

from math import tau
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QWidget
from qfluentwidgets import qconfig, setCustomStyleSheet

from zzz_od.gui.widgets import remielle_visual_preferences as preferences
from zzz_od.gui.widgets.remielle_theme import ribbon_gradient, skin_palette, translucent

if TYPE_CHECKING:
    from one_dragon_qt.windows.window import PhosWindow
    from zzz_od.gui.widgets.remielle_card import RemielleStage


class RemielleBackground(QWidget):
    """随承载区域缩放，完全透传鼠标与键盘事件。"""

    def __init__(self, parent: QWidget, asset_dir: Path | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._stage: RemielleStage | None = None
        self._motion_enabled = True
        self._phase = 0.
        self._clock = QTimer(self)
        self._clock.setInterval(83)
        self._clock.timeout.connect(self._advance)
        self._last_tick = 0.
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.lower()
        qconfig.themeChangedFinished.connect(self.update)

    def bind_stage(self, stage: RemielleStage) -> None:
        """仅主程序启用动态效果，安装器和目录选择器使用静态配色。"""
        self._stage = stage
        self.window().installEventFilter(self)
        self._sync_motion()

    def set_motion_enabled(self, enabled: bool) -> None:
        self._motion_enabled = enabled
        self._sync_motion()

    def _sync_motion(self) -> None:
        window = self.window()
        if (not self._motion_enabled or self._stage is None or not window.isVisible() or not window.isActiveWindow()
                or window.isMinimized() or preferences.reduce_motion() or preferences.increase_contrast()):
            self._clock.stop()
        elif not self._clock.isActive():
            self._last_tick = monotonic()
            self._clock.start()

    def _advance(self) -> None:
        self._sync_motion()
        if not self._clock.isActive():
            return
        now = monotonic()
        self._phase = (self._phase + min(now - self._last_tick, .25) * tau / 16) % tau
        self._last_tick = now
        if self._stage.isVisible():
            if not self._stage.visibleRegion().isEmpty():
                self._stage.set_phase(self._phase)
        else:
            self.update(0, 0, self.width(), 132)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
        if self._stage is not None and watched is self.window():
            if event.type() in (QEvent.Type.Hide, QEvent.Type.WindowDeactivate):
                self._clock.stop()
            elif event.type() in (QEvent.Type.Show, QEvent.Type.WindowActivate, QEvent.Type.WindowStateChange,
                                  QEvent.Type.ActivationChange, QEvent.Type.StyleChange, QEvent.Type.ThemeChange):
                self._sync_motion()
        return super().eventFilter(watched, event)

    def paintEvent(self, event: QPaintEvent) -> None:
        palette = skin_palette()
        painter = QPainter(self)
        painter.fillRect(event.rect(), QColor(palette.canvas))
        if event.rect().top() >= 132 or preferences.increase_contrast():
            return
        # 首页已有横幅，外层保持固定，避免两个色带叠加移动。
        home = self._stage is not None and self._stage.isVisible()
        area = QRectF(0, 0, self.width(), 132)
        painter.setOpacity(.34 if home else .85)
        painter.fillRect(area, ribbon_gradient(area, 0 if home else self._phase))
        painter.setOpacity(1)
        fade = QLinearGradient(area.topLeft(), area.bottomLeft())
        fade.setColorAt(.13, translucent(palette.canvas, 0))
        fade.setColorAt(1, QColor(palette.canvas))
        painter.fillRect(area, fade)


def install_remielle_background(window: PhosWindow, asset_dir: Path | None = None) -> RemielleBackground:
    """仅修改产品窗口承载层，复用 Fluent 的主题与控件绘制。"""
    for target, selector in ((window.areaWidget, '#areaWidget'), (window.stackedWidget, '#StackedWidget')):
        style = f'{selector} {{ background: transparent; border: none; }}'
        setCustomStyleSheet(target, style, style)
    background = RemielleBackground(window.areaWidget, asset_dir)
    # 安装器的父窗口在构造途中已经显示，新增子控件需要显式显示。
    background.show()
    return background
