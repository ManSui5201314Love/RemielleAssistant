"""生成组件共用的语义配色、轻微过渡和响应式排布。"""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, Qt, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import isDarkTheme

from zzz_od.gui.widgets.remielle_theme import skin_palette
from zzz_od.gui.widgets.remielle_visual_preferences import reduce_motion

SEMANTIC_COLORS: dict[str, tuple[str, str]] = {
    'stun': ('#946a2d', '#e1bd85'), 'support': ('#34765c', '#a1ceb8'),
    'attack': ('#9c4e68', '#e3aec2'), 'anomaly': ('#8054a0', '#cbb2e5'),
    'defense': ('#416e96', '#adcbe5'), 'resource': ('#7f7230', '#d6ca91'),
    'time': ('#526ba0', '#bac9eb'), 'success': ('#34765c', '#a1ceb8'),
    'warning': ('#946a2d', '#e1bd85'), 'danger': ('#a04c50', '#ecb1b3'),
    'info': ('#416e96', '#adcbe5'), 'neutral': ('#68616f', '#c3bccb'),
}
ALIASES: dict[str, str] = {'purple': 'anomaly', 'blue': 'info', 'amber': 'stun', 'green': 'support', 'rose': 'attack'}
AUTO_TONES: tuple[str, ...] = ('anomaly', 'info', 'support', 'stun', 'attack', 'resource', 'time', 'defense')


def semantic_color(token: str = 'auto', label: str = '') -> QColor:
    """语义优先；未知语义按文字稳定分配，重启和换窗口不会随机换色。"""
    token = ALIASES.get(token, token)
    if token == 'auto':
        for keyword, tone in (('击破', 'stun'), ('支援', 'support'), ('输出', 'attack'), ('异常', 'anomaly'),
                              ('防护', 'defense'), ('电量', 'resource'), ('菲林', 'resource'), ('时间', 'time'),
                              ('完成', 'success'), ('失败', 'danger'), ('未知', 'neutral')):
            if keyword in label:
                token = tone
                break
        else:
            token = AUTO_TONES[sum(ord(char) for char in label) % len(AUTO_TONES)]
    colors = SEMANTIC_COLORS.get(token, SEMANTIC_COLORS['neutral'])
    return QColor(colors[1 if isDarkTheme() else 0])


def plain_label(text: str, parent: QWidget, *, secondary: bool = False) -> QLabel:
    label = QLabel(text, parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    label.setProperty('secondary', secondary)
    font = label.font()
    font.setPointSizeF(10.5 if secondary else 13)
    label.setFont(font)
    label.setStyleSheet(f'color: {skin_palette().muted if secondary else skin_palette().text}; background: transparent;')
    return label


class SemanticButton(QPushButton):
    """不靠颜色单独表示选中；动画只改变本地底色，不改变控件尺寸。"""

    def __init__(self, label: str, parent: QWidget, accent: str = 'auto') -> None:
        super().__init__(parent)
        self.label: str = label
        self.accent: str = accent
        self._emphasis: float = 0
        self._transition: QVariantAnimation = QVariantAnimation(self)
        self._transition.setDuration(130)
        self._transition.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._transition.valueChanged.connect(self._animate)
        self.setCheckable(True)
        self.setMinimumHeight(52)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 10, 27, 10)
        self.caption: QLabel = plain_label(label, self)
        self.caption.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.caption)
        self.toggled.connect(self._toggle)
        self.apply_theme()

    def _toggle(self, selected: bool) -> None:
        font = self.caption.font()
        font.setBold(selected)
        self.caption.setFont(font)
        self.setAccessibleDescription('已选中' if selected else '未选中')
        self.update()
        self._transition.stop()
        if reduce_motion() or not self.isVisible():
            self._animate(1.0 if selected else 0.0)
            return
        self._transition.setStartValue(self._emphasis)
        self._transition.setEndValue(1.0 if selected else 0.0)
        self._transition.start()

    def _animate(self, value: float) -> None:
        self._emphasis = float(value)
        self.apply_theme()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self.isChecked():
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(skin_palette().text), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            path = QPainterPath()
            path.moveTo(self.width() - 20, 17)
            path.lineTo(self.width() - 17, 20)
            path.lineTo(self.width() - 12, 13)
            painter.drawPath(path)

    def apply_theme(self) -> None:
        palette = skin_palette()
        # plain_label 的局部样式优先于父按钮；换肤直接同步文字，动画帧只改底色。
        caption_style = f'color: {palette.text}; border: none; background: transparent;'
        if self.caption.styleSheet() != caption_style:
            self.caption.setStyleSheet(caption_style)
        color = semantic_color(self.accent, self.label)
        rgb = f'{color.red()}, {color.green()}, {color.blue()}'
        alpha = round((25 if isDarkTheme() else 16) + self._emphasis * 30)
        edge = round(35 + self._emphasis * 100)
        self.setStyleSheet(f'QPushButton {{ background: rgba({rgb}, {alpha}); border: 1px solid rgba({rgb}, {edge}); border-radius: 10px; }} '
                           f'QPushButton:hover {{ background: rgba({rgb}, {alpha + 12}); }} '
                           f'QPushButton:focus {{ border: 2px solid {palette.violet}; }}')


class ResponsiveGrid(QWidget):
    """只移动原控件；宽度变化不销毁组件和用户输入。"""

    def __init__(self, widgets: list[QWidget], parent: QWidget, *, minimum_column: int = 180,
                 maximum_columns: int = 4, vertical: bool = False) -> None:
        super().__init__(parent)
        self.widgets: list[QWidget] = widgets
        self.minimum_column: int = minimum_column
        self.maximum_columns: int = maximum_columns
        self.vertical: bool = vertical
        self._columns: int = 0
        self.grid: QGridLayout = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._arrange()

    def _arrange(self) -> None:
        columns = 1 if self.vertical else min(self.maximum_columns, max(1, (self.width() + 10) // (self.minimum_column + 10)))
        if columns == self._columns:
            return
        self._columns = columns
        while self.grid.count():
            self.grid.takeAt(0)
        for column in range(self.maximum_columns):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)
        for index, widget in enumerate(self.widgets):
            row, column = divmod(index, columns)
            self.grid.addWidget(widget, row, column)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange()
