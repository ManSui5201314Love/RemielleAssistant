"""回答内的队伍与流程讲解；点选始终只改变本地展示。"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QResizeEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import BodyLabel, CaptionLabel

from zzz_od.ai.diagram_tools import validate_diagrams
from zzz_od.gui.widgets.remielle_theme import skin_palette


class ChatDiagram(QWidget):
    """原生色块展示固定结构，不运行模型提供的 HTML、脚本或动作。"""

    def __init__(self, data: dict[str, Any], parent: QWidget) -> None:
        super().__init__(parent)
        self.data: dict[str, Any] = deepcopy(data)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(12)
        self.title: BodyLabel = BodyLabel(data['title'], self)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.title)
        self.grid: QGridLayout = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(10)
        layout.addLayout(self.grid)
        self.group: QButtonGroup = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        self.arrows: list[QLabel] = []
        self._columns: int = 0
        for index, item in enumerate(data['items']):
            button = QPushButton(self)
            button.setObjectName(f'diagramStep{index}')
            button.setCheckable(True)
            button.setMinimumHeight(68)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(item['label'])
            button.setToolTip(item['label'])
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
            inside = QVBoxLayout(button)
            inside.setContentsMargins(14, 10, 14, 10)
            inside.setSpacing(4)
            number = QLabel(f'{"队员" if data["kind"] == "team" else "步骤"} {index + 1}', button)
            number.setObjectName('diagramIndex')
            label = QLabel(item['label'], button)
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            for child in (number, label):
                child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                inside.addWidget(child)
            self.group.addButton(button, index)
            self.buttons.append(button)
        self.detail_heading: BodyLabel = BodyLabel(self)
        self.detail: QLabel = QLabel(self)
        self.detail_heading.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_heading.setWordWrap(True)
        self.detail_heading.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail.setWordWrap(True)
        self.detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.detail_heading)
        layout.addWidget(self.detail)
        self.basis: CaptionLabel = CaptionLabel(f'讲解示意 · {data["basis"]}', self)
        self.basis.setTextFormat(Qt.TextFormat.PlainText)
        self.basis.setWordWrap(True)
        self.basis.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.basis)
        self.group.idClicked.connect(self._select)
        self._arrange()
        self._select(0)
        self.apply_theme()

    def _select(self, index: int) -> None:
        item = self.data['items'][index]
        self.buttons[index].setChecked(True)
        self.detail_heading.setText(item['label'])
        self.detail.setText(item['detail'])
        self.updateGeometry()

    def _arrange(self) -> None:
        columns = len(self.buttons) if self.data['kind'] == 'team' else (2 if self.width() < 560 else 4)
        if columns == self._columns:
            return
        self._columns = columns
        while self.grid.count():
            self.grid.takeAt(0)
        for arrow in self.arrows:
            arrow.deleteLater()
        self.arrows.clear()
        for column in range(8):
            self.grid.setColumnStretch(column, 0)
        for index, button in enumerate(self.buttons):
            row, column = divmod(index, columns)
            self.grid.addWidget(button, row, column * 2)
            self.grid.setColumnStretch(column * 2, 1)
            if self.data['kind'] == 'flow' and column < columns - 1 and index < len(self.buttons) - 1:
                arrow = QLabel('→', self)
                arrow.setStyleSheet(f'color: {skin_palette().muted}; background: transparent;')
                arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.grid.addWidget(arrow, row, column * 2 + 1)
                self.arrows.append(arrow)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange()

    def apply_theme(self) -> None:
        palette = skin_palette()
        tones = (palette.violet, palette.aqua, palette.gold, palette.rose)
        for index, button in enumerate(self.buttons):
            color = QColor(tones[index % len(tones)])
            rgb = f'{color.red()}, {color.green()}, {color.blue()}'
            selector = f'QPushButton#diagramStep{index}'
            button.setStyleSheet(
                f'{selector} {{ background: rgba({rgb}, 22); border: 1px solid rgba({rgb}, 80); border-radius: 12px; }} '
                f'{selector}:hover {{ background: rgba({rgb}, 40); }} '
                f'{selector}:checked {{ background: rgba({rgb}, 48); border: 2px solid {tones[index % len(tones)]}; }} '
                f'{selector}:focus {{ border: 2px solid {palette.text}; }} '
                f'QLabel {{ background: transparent; color: {palette.text}; border: none; }} '
                f'QLabel#diagramIndex {{ color: {palette.muted}; font-size: 10pt; }}')
        self.detail.setStyleSheet(f'color: {palette.text}; background: transparent; font-size: 12pt;')
        self.basis.setTextColor(palette.muted, palette.muted)
        for arrow in self.arrows:
            arrow.setStyleSheet(f'color: {palette.muted}; background: transparent;')


class ChatDiagrams(QWidget):
    """同一消息刷新时复用已有图示，流式文字不会重置点选状态。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.cards: list[ChatDiagram] = []
        self._data: list[dict[str, Any]] = []
        self.flow: QVBoxLayout = QVBoxLayout(self)
        self.flow.setContentsMargins(0, 0, 0, 0)
        self.flow.setSpacing(18)
        self.hide()

    def set_diagrams(self, diagrams: list[dict[str, Any]]) -> None:
        validate_diagrams(diagrams)
        if diagrams == self._data:
            return
        self._data = deepcopy(diagrams)
        previous = {card.data['id']: card for card in self.cards}
        while self.flow.count():
            self.flow.takeAt(0)
        self.cards = []
        for diagram in diagrams:
            card = previous.pop(diagram['id'], None)
            if card is not None and card.data != diagram:
                card.deleteLater()
                card = None
            card = card or ChatDiagram(diagram, self)
            self.cards.append(card)
            self.flow.addWidget(card)
        for card in previous.values():
            card.deleteLater()
        self.setVisible(bool(diagrams))

    def apply_theme(self) -> None:
        for card in self.cards:
            card.apply_theme()
