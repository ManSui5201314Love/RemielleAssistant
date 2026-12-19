"""对话中的动态标题按可用宽度省略，完整内容保留在选项与提示中。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget
from qfluentwidgets import ComboBox


class ChatComboBox(ComboBox):
    """避免模型选项和网页标题触发 Fluent 下拉框的按文字扩宽。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(100)

    def setText(self, text: str) -> None:
        """只省略按钮文字；currentText 与下拉选项仍为完整原文。"""
        shown = self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(1, self.width() - 42))
        QPushButton.setText(self, shown)
        self.setToolTip(text)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """窗口缩放后重新计算省略，宽度由布局决定。"""
        super().resizeEvent(event)
        self.setText(self.currentText())
