"""按语义组织桌面配色与文字，继续使用现有主题切换机制。"""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, sin
from typing import Literal

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CheckBox,
    ExpandSettingCard,
    FluentIcon,
    HyperlinkButton,
    LineEdit,
    ListWidget,
    Pivot,
    PrimaryPushButton,
    PushButton,
    SettingCard,
    SubtitleLabel,
    SwitchButton,
    TitleLabel,
    TransparentTogglePushButton,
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
    on_accent: str
    hover: str
    selected: str
    success: str
    error: str


LIGHT_PALETTE = RemiellePalette(
    canvas='#fbf8fc', panel_top='#ffffff', panel_bottom='#fcf8fc',
    hero_top='#ffdae9', hero_bottom='#e5dcff', edge='#e7dbe5',
    text='#302338', muted='#66546b', violet='#66429a', rose='#a52560',
    aqua='#166c56', gold='#80500d', on_accent='#ffffff',
    hover='#f8eaf3', selected='#fad9e9', success='#146949', error='#af263c',
)
DARK_PALETTE = RemiellePalette(
    canvas='#1b1621', panel_top='#29222f', panel_bottom='#231c29',
    hero_top='#58223f', hero_bottom='#37244e', edge='#4b394c',
    text='#fff4fa', muted='#d2bbcf', violet='#d6b7ff', rose='#ffabc9',
    aqua='#8cddc5', gold='#ffcd89', on_accent='#361225',
    hover='#39293c', selected='#5a2943', success='#8de1c1', error='#ff9e9e',
)


def skin_palette(dark: bool | None = None) -> RemiellePalette:
    return DARK_PALETTE if (isDarkTheme() if dark is None else dark) else LIGHT_PALETTE


def tone_colors(tone: SkinTone = 'violet') -> tuple[QColor, QColor]:
    return QColor(getattr(LIGHT_PALETTE, tone)), QColor(getattr(DARK_PALETTE, tone))


def translucent(color: str, alpha: int) -> QColor:
    result = QColor(color)
    result.setAlpha(alpha)
    return result


def ribbon_gradient(area: QRectF, phase: float, *, feather: bool = False) -> QLinearGradient:
    """沿标题移动色带中心，首尾相接。首页右侧渐隐，保留原图色彩。"""
    palette = skin_palette()
    pink, lilac = QColor(palette.hero_top), QColor(palette.hero_bottom)
    light = QColor('#67304d' if isDarkTheme() else '#fff1f5')
    # 两个波峰的轨迹不同，避免整块画面来回平移。
    slope = .35 + .34 * cos(phase)
    wash = QLinearGradient(area.left(), area.top(), area.right(), area.top() + area.height() * slope)
    wash.setColorAt(0, pink)
    wash.setColorAt(.28 + .18 * sin(phase), light)
    wash.setColorAt(.62 + .13 * cos(phase), lilac)
    if feather:
        wash.setColorAt(1, translucent(palette.hero_bottom, 0))
    else:
        wash.setColorAt(.93 + .06 * sin(phase), pink)
    return wash


def apply_primary_skin(button: PrimaryPushButton | TransparentTogglePushButton) -> None:
    """只修改产品操作按钮，不覆盖用户保存的全局主题色。"""
    # 筛选按钮只在选中时使用强调色；其余状态保留透明背景。
    selector = 'TransparentTogglePushButton:checked' if isinstance(button, TransparentTogglePushButton) else 'PrimaryPushButton'
    styles: list[str] = []
    for dark in (False, True):
        palette = skin_palette(dark)
        normal = palette.rose
        hover, pressed = ('#ffc4da', '#f592b7') if dark else ('#901d54', '#791845')
        styles.append(f'''
            {selector} {{
                background: {normal}; color: {palette.on_accent};
                border: 1px solid transparent; border-radius: 8px;
            }}
            {selector}:hover {{ background: {hover}; }}
            {selector}:pressed {{ background: {pressed}; }}
            {selector}:focus {{ border: 2px solid {palette.text}; }}
            {selector}:disabled {{
                background: {palette.hover}; color: {palette.muted};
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
                background: {palette.hover};
                border-color: {palette.rose};
            }}
            PushButton:pressed {{ background: {palette.selected}; }}
            PushButton:focus {{ border: 2px solid {palette.rose}; }}
        ''')
    setCustomStyleSheet(button, styles[0], styles[1])


def apply_control_skin(root: QWidget) -> None:
    """使用控件公开的主题接口，不改全局主题配置或控件行为。"""
    for control in [root, *root.findChildren(QWidget)]:
        apply_text_style(control)
        if control.property('remielleControlSkin'):
            continue
        if isinstance(control, PrimaryPushButton | TransparentTogglePushButton):
            apply_primary_skin(control)
        elif isinstance(control, SwitchButton):
            control.setCheckedIndicatorColor(LIGHT_PALETTE.rose, DARK_PALETTE.rose)
        elif isinstance(control, CheckBox | ListWidget):
            control.setCheckedColor(LIGHT_PALETTE.rose, DARK_PALETTE.rose)
        elif isinstance(control, LineEdit):
            control.setCustomFocusedBorderColor(LIGHT_PALETTE.rose, DARK_PALETTE.rose)
        elif isinstance(control, Pivot):
            control.setIndicatorColor(LIGHT_PALETTE.rose, DARK_PALETTE.rose)
        elif isinstance(control, HyperlinkButton):
            setCustomStyleSheet(control,
                                f'HyperlinkButton {{ color: {LIGHT_PALETTE.rose}; }}',
                                f'HyperlinkButton {{ color: {DARK_PALETTE.rose}; }}')
        else:
            continue
        control.setProperty('remielleControlSkin', True)


def apply_text_style(control: QWidget) -> None:
    """只给产品子树设置桌面字号，不改变应用全局字体或已存主题色。"""
    sizes = ((TitleLabel, 21.0), (SubtitleLabel, 15.0),
             (CaptionLabel, 10.5), (BodyLabel, 13.0))
    for kind, size in sizes:
        if isinstance(control, kind):
            font = control.font()
            font.setPointSizeF(size)
            control.setFont(font)
            if isinstance(control, BodyLabel | CaptionLabel):
                control.setTextColor(LIGHT_PALETTE.text if isinstance(control, BodyLabel) else LIGHT_PALETTE.muted,
                                     DARK_PALETTE.text if isinstance(control, BodyLabel) else DARK_PALETTE.muted)
            return
    if isinstance(control, PushButton | HyperlinkButton | CheckBox):
        font = control.font()
        font.setPointSizeF(10.5)
        control.setFont(font)


def apply_settings_skin(root: QWidget) -> None:
    """为现有设置卡绘制产品材质，不替换控件、信号或配置适配器。"""
    apply_control_skin(root)
    for card in root.findChildren(SettingCard):
        if card.property('remielleSettingsSkin'):
            continue
        card.setProperty('remielleSettingsSkin', True)
        styles = []
        for dark in (False, True):
            palette = skin_palette(dark)
            styles.append(f'SettingCard QLabel {{ font-size: 13pt; color: {palette.text}; }} '
                          f'SettingCard QLabel#titleLabel {{ font-size: 13pt; color: {palette.text}; }} '
                          f'SettingCard QLabel#contentLabel {{ font-size: 10.5pt; color: {palette.muted}; }}')
        # QLabel 没有注册 Fluent 的样式监听器，附加样式放在已注册的设置卡上。
        setCustomStyleSheet(card, styles[0], styles[1])
        if card.contentLabel.text():
            title_font, content_font = card.titleLabel.font(), card.contentLabel.font()
            title_font.setPointSizeF(13)
            content_font.setPointSizeF(10.5)
            # 不提前单独 polish 子标签，否则 Qt 会缓存旧的父级像素字体。
            height = QFontMetrics(title_font).height() + QFontMetrics(content_font).height() + 20
            card.setFixedHeight(max(card.height(), height))
            # 展开组在创建时缓存标题栏高度。换字体后同步滚动区，避免第二行被裁切。
            group = card.parentWidget()
            if isinstance(group, ExpandSettingCard) and group.card is card:
                group.setViewportMargins(0, card.height(), 0, 0)
                group.setFixedHeight(card.height() + (group.view.height() if group.isExpand else 0))
        # 展开组已经去掉子卡边框，保留它的原有绘制约定。
        if 'paintEvent' in card.__dict__:
            continue

        def paint(event: QPaintEvent, target: SettingCard = card) -> None:
            palette = skin_palette()
            painter = QPainter(target)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QColor(palette.panel_top))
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

    def set_icon(self, icon: FluentIcon) -> None:
        if self._icon != icon:
            self._icon = icon
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        color = getattr(skin_palette(), self._tone)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(translucent(color, 30 if isDarkTheme() else 24))
        painter.drawRoundedRect(QRectF(self.rect()), 10, 10)
        size = round(self.width() * .48)
        margin = (self.width() - size) / 2
        self._icon.render(painter, QRectF(margin, margin, size, size), fill=color)
