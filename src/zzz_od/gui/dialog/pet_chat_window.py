"""桌宠的独立对话视图，复用主窗口的唯一对话控制器。"""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, PushButton

from one_dragon.utils.os_utils import get_resource_path
from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface
from zzz_od.gui.widgets.remielle_background import RemielleBackground

if TYPE_CHECKING:
    from zzz_od.gui.services.chat_controller import ChatController


class PetChatWindow(QWidget):
    """关闭只隐藏视图，不取消或复制正在运行的对话。"""

    assistant_requested = Signal()

    def __init__(self, controller: ChatController) -> None:
        super().__init__(None, Qt.WindowType.Window)
        self.setWindowTitle('和蕾米埃尔聊聊 · 桌宠对话')
        self.setWindowIcon(QIcon(get_resource_path('assets', 'ui', 'logo.ico')))
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setMinimumSize(640, 660)
        self.resize(700, 760)
        self._positioned: bool = False
        self.background: RemielleBackground = RemielleBackground(self)
        self.background.show()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        header = QHBoxLayout()
        header.setContentsMargins(20, 0, 20, 0)
        header.addWidget(CaptionLabel('桌宠对话 · 与小助手当前账号同步', self))
        header.addStretch()
        self.assistant_button: PushButton = PushButton('打开小助手', self)
        self.assistant_button.clicked.connect(self.assistant_requested.emit)
        header.addWidget(self.assistant_button)
        layout.addLayout(header)
        self.page: RemielleChatInterface = RemielleChatInterface(controller, self)
        layout.addWidget(self.page)

    def show_near(self, position: QPoint | None = None) -> None:
        """首次放在桌宠附近，后续打开保留用户在当前进程中的位置。"""
        anchor = self.pos() if self._positioned else position
        screen = QGuiApplication.screenAt(anchor) if anchor is not None else None
        screen = screen or QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.resize(min(self.width(), area.width() - 24), min(self.height(), area.height() - 24))
            target = position if position is not None and not self._positioned else self.pos()
            if not self._positioned and position is None:
                target = area.center() - QPoint(self.width() // 2, self.height() // 2)
            self.move(max(area.left(), min(target.x(), area.right() - self.width() + 1)),
                      max(area.top(), min(target.y(), area.bottom() - self.height() + 1)))
        self._positioned = True
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.page.on_interface_shown()
        self.page.input.setFocus()
