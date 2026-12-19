"""主要页面共用的标题层级；操作和窄窗口排列保留在同一个布局中。"""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPolygonF, QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QWidget
from qfluentwidgets import TitleLabel, qconfig

from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    apply_control_skin,
    skin_palette,
)


class WingMark(QWidget):
    """错开的羽片呼应角色发饰。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedSize(30, 34)
        qconfig.themeChangedFinished.connect(self.update)

    def paintEvent(self, event: QPaintEvent) -> None:
        colors = skin_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for offset, color, length in ((0, colors.rose, 13), (8, colors.violet, 23), (16, colors.gold, 10)):
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(offset, 22), QPointF(offset + 8, 26 - length),
                                           QPointF(offset + 12, 24 - length), QPointF(offset + 5, 29)]))


class RemiellePageHeader(QWidget):
    """保留标题与直接操作，窄窗口把操作移到下一行。"""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row: QBoxLayout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(12)
        column = QHBoxLayout()
        column.setSpacing(10)
        column.addWidget(WingMark(self))
        self.title: TitleLabel = TitleLabel(title, self)
        self.title.setTextColor(LIGHT_PALETTE.text, DARK_PALETTE.text)
        column.addWidget(self.title, 1)
        self.row.addLayout(column, 1)
        self.actions: QHBoxLayout = QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(8)
        self.row.addLayout(self.actions)
        apply_control_skin(self)

    def add_action(self, widget: QWidget) -> None:
        self.actions.addWidget(widget)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.row.setDirection(QBoxLayout.Direction.TopToBottom if self.width() < 570
                              else QBoxLayout.Direction.LeftToRight)
