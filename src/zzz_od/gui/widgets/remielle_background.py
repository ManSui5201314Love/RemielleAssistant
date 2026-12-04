"""主窗口的中性内容底色，随现有主题切换。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QWidget
from qfluentwidgets import qconfig, setCustomStyleSheet

from zzz_od.gui.widgets.remielle_theme import skin_palette

if TYPE_CHECKING:
    from one_dragon_qt.windows.window import PhosWindow


class RemielleBackground(QWidget):
    """随承载区域缩放，完全透传鼠标与键盘事件。"""

    def __init__(self, parent: QWidget, asset_dir: Path | None = None) -> None:
        super().__init__(parent)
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
        # 内容表面保持实色；角色 CG 集中在欢迎卡，避免遮挡正文或重复人物。
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(skin_palette().canvas))


def install_remielle_background(window: PhosWindow, asset_dir: Path | None = None) -> RemielleBackground:
    """仅修改产品窗口承载层，复用 Fluent 的主题与控件绘制。"""
    for target, selector in ((window.areaWidget, '#areaWidget'), (window.stackedWidget, '#StackedWidget')):
        style = f'{selector} {{ background: transparent; border: none; }}'
        setCustomStyleSheet(target, style, style)
    background = RemielleBackground(window.areaWidget, asset_dir)
    # 安装器的父窗口在构造途中已经显示，新增子控件需要显式显示。
    background.show()
    return background
