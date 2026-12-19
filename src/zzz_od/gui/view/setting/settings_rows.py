"""账号页和设置页共用的扁平设置行，不替换控件或重复绑定适配器。"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QSizePolicy, QWidget
from qfluentwidgets import ExpandSettingCard, SettingCard, SettingCardGroup

from zzz_od.gui.widgets.remielle_theme import apply_settings_skin, skin_palette


class _WrapHint(QObject):
    """行宽或提示内容改变时，按文字实际高度同步展开组的头部。"""

    def __init__(self, card: SettingCard) -> None:
        super().__init__(card)
        self.card: SettingCard = card
        self._pending: QTimer = QTimer(self)
        self._pending.setSingleShot(True)
        self._pending.timeout.connect(self._measure)
        label = card.contentLabel
        label.setWordWrap(True)
        label.setMaximumWidth(16777215)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        card.vBoxLayout.setAlignment(label, Qt.AlignmentFlag.AlignVCenter)
        card.hBoxLayout.setStretchFactor(card.vBoxLayout, 4)
        label.installEventFilter(self)
        card.installEventFilter(self)
        self._pending.start(0)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self._pending.start(0)
        return False

    def _measure(self) -> None:
        row = self.card
        hint = row.contentLabel
        if not row.isVisible() or hint.width() <= 0:
            return
        lines = 0 if hint.isHidden() else max(0, hint.heightForWidth(hint.width()))
        if hint.height() != lines:
            hint.setFixedHeight(lines)
        height = max(54, row.titleLabel.sizeHint().height() + lines + 22)
        if row.height() == height:
            return
        row.setFixedHeight(height)
        group = row.parentWidget()
        if isinstance(group, ExpandSettingCard) and group.card is row:
            group.setViewportMargins(0, height, 0, 0)
            group.setFixedHeight(height + (group.viewLayout.sizeHint().height() if group.isExpand else 0))


def style_rows(page: QWidget) -> None:
    apply_settings_skin(page)
    for group in page.findChildren(SettingCardGroup):
        font = group.titleLabel.font()
        font.setBold(True)
        font.setPointSizeF(13.5)
        group.titleLabel.setFont(font)
        group.cardLayout.setSpacing(0)
    for card in page.findChildren(SettingCard):
        if card.property('remielleRow'):
            continue
        card.setProperty('remielleRow', True)
        if card.height() <= 80 and (card.contentLabel.text() or card.property('wrapContent')
                                   or hasattr(card, 'default_content')):
            _WrapHint(card)
        elif card.height() <= 54:
            card.setFixedHeight(54)

        def paint(event: QPaintEvent, row: SettingCard = card) -> None:
            palette = skin_palette()
            painter = QPainter(row)
            painter.setPen(QColor(palette.edge))
            active = row.property('located')
            painter.fillRect(row.rect(), QColor(palette.selected if active else palette.panel_top))
            painter.drawLine(46, row.height() - 1, row.width() - 16, row.height() - 1)
            if active:
                painter.fillRect(0, 10, 3, row.height() - 20, QColor(palette.violet))

        card.paintEvent = paint
        card.update()
