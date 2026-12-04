"""主要页面共用的标题层级；操作和窄窗口排列保留在同一个布局中。"""

from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, TitleLabel

from zzz_od.gui.widgets.remielle_theme import DARK_PALETTE, LIGHT_PALETTE


class RemiellePageHeader(QWidget):
    """小标题、正文标题和说明；窄窗口把操作移到下一行。"""

    def __init__(self, title: str, description: str, section: str,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row: QBoxLayout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(12)
        column = QVBoxLayout()
        column.setSpacing(6)
        self.eyebrow: CaptionLabel = CaptionLabel(f'REMIELLE / {section.upper()}', self)
        self.eyebrow.setTextColor(LIGHT_PALETTE.violet, DARK_PALETTE.violet)
        self.title: TitleLabel = TitleLabel(title, self)
        self.title.setTextColor(LIGHT_PALETTE.text, DARK_PALETTE.text)
        self.description: BodyLabel = BodyLabel(description, self)
        self.description.setWordWrap(True)
        self.description.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        for label in (self.eyebrow, self.title, self.description):
            column.addWidget(label)
        self.row.addLayout(column, 1)
        self.actions: QHBoxLayout = QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(8)
        self.row.addLayout(self.actions)

    def add_action(self, widget: QWidget) -> None:
        self.actions.addWidget(widget)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.row.setDirection(QBoxLayout.Direction.TopToBottom if self.width() < 570
                              else QBoxLayout.Direction.LeftToRight)
