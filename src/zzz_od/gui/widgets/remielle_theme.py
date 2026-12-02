"""产品的深浅配色与材质，继续使用 Fluent 的主题切换机制。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget
from qfluentwidgets import (
    FluentIcon,
    PrimaryPushButton,
    PushButton,
    SettingCard,
    isDarkTheme,
    qconfig,
    setCustomStyleSheet,
)

SkinTone = Literal['violet', 'rose', 'aqua', 'gold']


@dataclass(frozen=True)
class RemiellePalette:
    """浅色与深色使用同一组语义颜色，正文和装饰各自保持对比度。"""

    canvas: str
    panel_top: str
    panel_bottom: str
    hero_top: str
    hero_bottom: str
    edge: str
    text: str
    muted: str
    violet: str
    rose: str
    aqua: str
    gold: str


LIGHT_PALETTE = RemiellePalette(
    canvas='#f2edf8', panel_top='#fffaff', panel_bottom='#efedf9',
    hero_top='#fff5fc', hero_bottom='#e3e9fa', edge='#c6b3da',
    text='#352c48', muted='#756780', violet='#7a56a7', rose='#b75986',
    aqua='#397b85', gold='#8d6e3c',
)
DARK_PALETTE = RemiellePalette(
    canvas='#1c192b', panel_top='#353049', panel_bottom='#26293f',
    hero_top='#442e4f', hero_bottom='#242f4b', edge='#8f78b8',
    text='#f4ecff', muted='#c5b9d6', violet='#c6b1f3', rose='#eca8c9',
    aqua='#91ced2', gold='#e0c18f',
)


def skin_palette(dark: bool | None = None) -> RemiellePalette:
    return DARK_PALETTE if (isDarkTheme() if dark is None else dark) else LIGHT_PALETTE


def tone_colors(tone: SkinTone = 'violet') -> tuple[QColor, QColor]:
    return QColor(getattr(LIGHT_PALETTE, tone)), QColor(getattr(DARK_PALETTE, tone))


def translucent(color: str, alpha: int) -> QColor:
    result = QColor(color)
    result.setAlpha(alpha)
    return result


def apply_primary_skin(button: PrimaryPushButton) -> None:
    """只修改产品操作按钮，不覆盖用户保存的全局主题色。"""
    styles: list[str] = []
    for dark in (False, True):
        palette = skin_palette(dark)
        foreground = '#261d37' if dark else '#ffffff'
        normal, hover, pressed = ('#c6b1f3', '#d7c5ff', '#b49cde') if dark else (
            '#8060ac', '#9271bd', '#6d4e98')
        styles.append(f'''
            PrimaryPushButton {{
                background: {normal}; color: {foreground};
                border: 1px solid {palette.edge}; border-radius: 7px;
            }}
            PrimaryPushButton:hover {{ background: {hover}; }}
            PrimaryPushButton:pressed {{ background: {pressed}; }}
            PrimaryPushButton:disabled {{
                background: {'#49415c' if dark else '#ddd3e9'};
                color: {'#a89db7' if dark else '#8a7f96'};
                border-color: transparent;
            }}
        ''')
    setCustomStyleSheet(button, styles[0], styles[1])


def apply_entry_skin(button: PushButton) -> None:
    """保留原生按钮的键盘与点击行为，为整张工具入口增加层次。"""
    styles: list[str] = []
    for dark in (False, True):
        palette = skin_palette(dark)
        styles.append(f'''
            PushButton {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 {palette.panel_top}, stop:1 {palette.panel_bottom});
                border: 1px solid {'#675677' if dark else '#d6c7e2'};
                border-radius: 12px;
            }}
            PushButton:hover {{
                background: {'#413854' if dark else '#f7eafb'};
                border-color: {palette.violet};
            }}
            PushButton:pressed {{ background: {'#332a46' if dark else '#e9dcf3'}; }}
            PushButton:focus {{ border-color: {palette.violet}; }}
        ''')
    setCustomStyleSheet(button, styles[0], styles[1])


def apply_settings_skin(root: QWidget) -> None:
    """为现有设置卡绘制产品材质，不替换控件、信号或配置适配器。"""
    for card in root.findChildren(SettingCard):
        # 展开组已经去掉子卡边框，保留它的原有绘制约定。
        if 'paintEvent' in card.__dict__:
            continue

        def paint(event: QPaintEvent, target: SettingCard = card) -> None:
            palette = skin_palette()
            painter = QPainter(target)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            gradient = QLinearGradient(0, 0, target.width(), target.height())
            gradient.setColorAt(0, translucent(palette.panel_top, 238))
            gradient.setColorAt(1, translucent(palette.panel_bottom, 222))
            painter.setBrush(gradient)
            painter.setPen(QPen(translucent(palette.edge, 96), 1))
            painter.drawRoundedRect(QRectF(target.rect()).adjusted(1, 1, -1, -1), 9, 9)

        card.paintEvent = paint
        qconfig.themeChangedFinished.connect(card.update)
        card.update()


class RemielleIconBadge(QWidget):
    """带柔和底色的小图标，主题切换时同步重新绘制。"""

    def __init__(self, icon: FluentIcon, parent: QWidget | None = None,
                 tone: SkinTone = 'violet') -> None:
        super().__init__(parent)
        self._icon: FluentIcon = icon
        self._tone: SkinTone = tone
        self.setFixedSize(34, 34)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        qconfig.themeChangedFinished.connect(self.update)

    def paintEvent(self, event: QPaintEvent) -> None:
        color = getattr(skin_palette(), self._tone)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(translucent(color, 30 if isDarkTheme() else 24))
        painter.drawRoundedRect(QRectF(self.rect()), 10, 10)
        self._icon.render(painter, QRectF(9, 9, 16, 16), fill=color)
