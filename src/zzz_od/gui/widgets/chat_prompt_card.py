"""欢迎页的建议入口；只填写输入框，不直接启动请求。"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, FluentIcon, PushButton

from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    RemielleIconBadge,
    apply_entry_skin,
)


class ChatPromptDeck(QWidget):
    """与 HTML 相同的三个建议卡，窄窗口自动排列为三行。"""

    prompt_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.row: QBoxLayout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(10)
        self.buttons: list[PushButton] = []
        self.badges: list[RemielleIconBadge] = []
        for title, note, icon, prompt in (
            ('聊聊今天  ›', '给今天留一点轻松的时间。', FluentIcon.CHAT,
             '蕾米埃尔，今天有点累，陪我聊聊吧。'),
            ('看看今日任务  ›', '先看记录，再安排日常。', FluentIcon.CALENDAR,
             '帮我看看今天的任务记录'),
            ('一起安排日常  ›', '时间由你决定，我来记好。', FluentIcon.HISTORY,
             '帮我整理一个每天运行日常的定时计划，先和我确认时间'),
        ):
            button = PushButton(parent=self)
            button.setAccessibleName(title.replace('  ›', ''))
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setFixedHeight(106)
            apply_entry_skin(button)
            layout = QVBoxLayout(button)
            layout.setContentsMargins(14, 10, 14, 10)
            layout.setSpacing(4)
            badge = RemielleIconBadge(icon, button)
            self.badges.append(badge)
            heading = BodyLabel(title, button)
            caption = CaptionLabel(note, button)
            caption.setWordWrap(True)
            caption.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
            for child in (badge, heading, caption):
                child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                layout.addWidget(child)
            button.clicked.connect(lambda checked=False, value=prompt: self.prompt_requested.emit(value))
            self.buttons.append(button)
            self.row.addWidget(button, 1)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        narrow = self.width() < 440
        self.row.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
        for button, badge in zip(self.buttons, self.badges, strict=True):
            badge.setVisible(not narrow)
            button.setFixedHeight(70 if narrow else 112)
