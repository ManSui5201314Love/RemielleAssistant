"""CG 背景上的内容卡片，保持 Fluent 交互与足够的正文对比度。"""

from PySide6.QtGui import QColor
from qfluentwidgets import SimpleCardWidget, isDarkTheme


class RemielleCard(SimpleCardWidget):
    """保留轻微透光，避免底图的羽翼线条穿过密集设置文字。"""

    def _normalBackgroundColor(self) -> QColor:
        return QColor(39, 36, 50, 234) if isDarkTheme() else QColor(255, 255, 255, 226)
