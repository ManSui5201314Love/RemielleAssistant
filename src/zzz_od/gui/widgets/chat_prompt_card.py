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
    """宽窗按主题配色，窄窗收起说明保留三个可点的短入口。"""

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
        self.captions: list[CaptionLabel] = []
        for title, note, icon, tone, prompt in (
            ('陪我聊聊', '说说今天的事', FluentIcon.CHAT, 'rose',
             '蕾米埃尔，今天有点累，陪我聊聊吧。'),
            ('查看今日任务', '看看还有哪些没做', FluentIcon.CALENDAR, 'aqua',
             '帮我看看今天的任务记录'),
            ('安排每日计划', '先选时间，再确认', FluentIcon.HISTORY, 'violet',
             '帮我整理一个每天运行日常的定时计划，先和我确认时间'),
        ):
            button = PushButton(parent=self)
            button.setAccessibleName(title)
            button.setToolTip(prompt)
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setFixedHeight(106)
            apply_entry_skin(button)
            layout = QVBoxLayout(button)
            layout.setContentsMargins(14, 10, 14, 10)
            layout.setSpacing(4)
            badge = RemielleIconBadge(icon, button, tone)
            self.badges.append(badge)
            heading = BodyLabel(title, button)
            caption = CaptionLabel(note, button)
            self.captions.append(caption)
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
        for button, badge, caption in zip(self.buttons, self.badges, self.captions, strict=True):
            badge.setVisible(not narrow)
            caption.setVisible(self.width() >= 520)
            button.setFixedHeight(46 if narrow else 86 if self.width() < 520 else 110)
