"""产品的深浅配色与材质，继续使用 Fluent 的主题切换机制。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget
from qfluentwidgets import (
    CheckBox,
    FluentIcon,
    HyperlinkButton,
    ListWidget,
    Pivot,
    PrimaryPushButton,
    PushButton,
    SettingCard,
    SwitchButton,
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
    canvas='#f5f5fa', panel_top='#ffffff', panel_bottom='#fbfaff',
    hero_top='#f9eef7', hero_bottom='#e9edfb', edge='#e2dfea',
    text='#292735', muted='#797586', violet='#8164b5', rose='#bd648e',
    aqua='#438b95', gold='#a27b42',
)
DARK_PALETTE = RemiellePalette(
    canvas='#181923', panel_top='#242530', panel_bottom='#222430',
    hero_top='#35283d', hero_bottom='#272e43', edge='#3c3c4b',
    text='#efeef5', muted='#a5a2b4', violet='#bc9be5', rose='#e9a5c4',
    aqua='#83bbc1', gold='#d5ba88',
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
        normal, hover, pressed = ('#bc9be5', '#d0b2ef', '#ac88d6') if dark else (
            '#8164b5', '#9275c4', '#7053a4')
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
                background: {palette.panel_top};
                border: 1px solid {palette.edge};
                border-radius: 12px;
            }}
            PushButton:hover {{
                background: {'#30303f' if dark else '#f7f4fb'};
                border-color: {palette.violet};
            }}
            PushButton:pressed {{ background: {'#393246' if dark else '#ebe4f5'}; }}
            PushButton:focus {{ border-color: {palette.violet}; }}
        ''')
    setCustomStyleSheet(button, styles[0], styles[1])


def apply_control_skin(root: QWidget) -> None:
    """使用控件公开的主题接口，不改全局主题配置或控件行为。"""
    for control in [root, *root.findChildren(QWidget)]:
        if control.property('remielleControlSkin'):
            continue
        if isinstance(control, PrimaryPushButton):
            apply_primary_skin(control)
        elif isinstance(control, SwitchButton):
            control.setCheckedIndicatorColor(LIGHT_PALETTE.violet, DARK_PALETTE.violet)
        elif isinstance(control, CheckBox | ListWidget):
            control.setCheckedColor(LIGHT_PALETTE.violet, DARK_PALETTE.violet)
        elif isinstance(control, Pivot):
            control.setIndicatorColor(LIGHT_PALETTE.violet, DARK_PALETTE.violet)
        elif isinstance(control, HyperlinkButton):
            setCustomStyleSheet(control,
                                f'HyperlinkButton {{ color: {LIGHT_PALETTE.violet}; }}',
                                f'HyperlinkButton {{ color: {DARK_PALETTE.violet}; }}')
        else:
            continue
        control.setProperty('remielleControlSkin', True)


def apply_settings_skin(root: QWidget) -> None:
    """为现有设置卡绘制产品材质，不替换控件、信号或配置适配器。"""
    apply_control_skin(root)
    for card in root.findChildren(SettingCard):
        # 展开组已经去掉子卡边框，保留它的原有绘制约定。
        if 'paintEvent' in card.__dict__:
            continue

        def paint(event: QPaintEvent, target: SettingCard = card) -> None:
            palette = skin_palette()
            painter = QPainter(target)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            gradient = QLinearGradient(0, 0, target.width(), target.height())
            gradient.setColorAt(0, QColor(palette.panel_top))
            gradient.setColorAt(1, QColor(palette.panel_bottom))
            painter.setBrush(gradient)
            painter.setPen(QPen(QColor(palette.edge), 1))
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
