"""原生聊天消息、受限 Markdown 和固定输入区。"""
from __future__ import annotations

import math
import re
from copy import deepcopy
from typing import Any
from urllib.parse import urlsplit

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QInputMethodEvent,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QPen,
    QPixmap,
    QResizeEvent,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    TextEdit,
    TransparentToolButton,
)

from one_dragon.utils.os_utils import get_resource_path
from zzz_od.ai.task_receipt import valid_receipt
from zzz_od.ai.web_tools import public_url
from zzz_od.gui.generative_ui.renderer import UIContent
from zzz_od.gui.widgets.chat_diagram import ChatDiagrams
from zzz_od.gui.widgets.chat_markdown import ChatMarkdown
from zzz_od.gui.widgets.chat_task_receipt import ChatTaskReceipt
from zzz_od.gui.widgets.chat_tool_card import ChatToolCard
from zzz_od.gui.widgets.remielle_theme import skin_palette


class ChatAvatar(QWidget):
    """复用应用已有角色图标，不下载或修改用户的 GIF。"""

    def __init__(self, parent: QWidget | None = None, size: int = 36) -> None:
        super().__init__(parent)
        self.picture: QPixmap = QPixmap(get_resource_path('assets', 'ui', 'remielle', 'app-icon.png'))
        self._avatar = QPixmap()
        self.setFixedSize(size, size)
        self.setAccessibleName('蕾米埃尔头像')

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), self.width() / 2, self.height() / 2)
        painter.setClipPath(path)
        painter.fillRect(self.rect(), QColor(skin_palette().panel_bottom))
        if not self.picture.isNull():
            # 原图比标题头像大很多，先按当前屏幕的物理像素平滑缩小，避免纹理闪烁和锯齿。
            pixels = round(self.width() * self.devicePixelRatioF())
            if self._avatar.width() != pixels:
                self._avatar = self.picture.scaledToWidth(pixels, Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(self.rect(), self._avatar)


class ChatComposer(TextEdit):
    """Enter 发送；输入法候选确认和 Shift+Enter 保持正常编辑。"""

    submitted = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preedit: bool = False
        self.setAcceptRichText(False)
        self.setAccessibleName('对话输入框')
        font = self.font()
        font.setPointSizeF(13)
        self.setFont(font)
        self.setFixedHeight(50)
        self.document().documentLayout().documentSizeChanged.connect(self._fit_draft)

    def _fit_draft(self) -> None:
        """按实际换行增高，超出六行后保留正文阅读空间。"""
        height = max(50, min(136, math.ceil(self.document().size().height()) + 12))
        if self.height() != height:
            self.setFixedHeight(height)

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:
        self._preedit = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not self._preedit
                and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class ChatActionButton(QAbstractButton):
    """输入区的发送箭头与停止方块，固定几何避免小按钮裁切图标。"""

    def __init__(self, parent: QWidget | None = None, *, stop: bool = False) -> None:
        super().__init__(parent)
        self._stop: bool = stop
        self.setFixedSize(34, 34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        title = '停止生成' if stop else '发送消息'
        self.setToolTip(title)
        self.setAccessibleName(title)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QColor(skin_palette().violet)
        if not self.isEnabled():
            fill.setAlpha(80)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawEllipse(QRectF(1, 1, 32, 32))
        color = QColor(skin_palette().on_accent)
        if self._stop:
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(12, 12, 10, 10), 2, 2)
        else:
            painter.setPen(QPen(color, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawLine(QPointF(17, 24), QPointF(17, 10))
            painter.drawLine(QPointF(11, 16), QPointF(17, 10))
            painter.drawLine(QPointF(23, 16), QPointF(17, 10))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(skin_palette().violet), 1))
            painter.drawEllipse(QRectF(0.5, 0.5, 33, 33))


class ChatSources(QWidget):
    """答案内的可展开来源，只为工具验证过的公开地址创建按钮。"""

    open_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sources: list[dict[str, Any]] = []
        self.rows: list[QPushButton] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(4)
        self.toggle: QPushButton = QPushButton(self)
        self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle.setCheckable(True)
        layout.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.entries: QWidget = QWidget(self)
        self.entries_layout: QVBoxLayout = QVBoxLayout(self.entries)
        self.entries_layout.setContentsMargins(0, 0, 0, 0)
        self.entries_layout.setSpacing(4)
        layout.addWidget(self.entries)
        self.entries.hide()
        self.toggle.toggled.connect(self.entries.setVisible)
        self.hide()

    def set_sources(self, sources: list[dict[str, Any]]) -> None:
        valid = [dict(item) for item in sources if public_url(item.get('url'))]
        if valid == self._sources:
            return
        self._sources = valid
        while self.entries_layout.count():
            self.entries_layout.takeAt(0).widget().deleteLater()
        self.rows = []
        for index, source in enumerate(valid, 1):
            title = source['title'].replace('\n', ' ')
            domain = urlsplit(source['url']).hostname or ''
            button = QPushButton(self.entries)
            button.setProperty('fullTitle', f'{index:02d}   {title}  ·  {domain}')
            button.setToolTip(f"{title}\n{source['url']}")
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setFixedHeight(32)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, url=source['url']: self.open_requested.emit(url))
            self.entries_layout.addWidget(button)
            self.rows.append(button)
        self.toggle.setText(f'查阅了 {len(valid)} 个来源  ›')
        self.setVisible(bool(valid))
        self.apply_theme()
        self._elide()

    def apply_theme(self) -> None:
        palette = skin_palette()
        self.setStyleSheet(f'QPushButton {{ color: {palette.violet}; background: transparent; '
                           'border: none; text-align: left; padding: 4px 2px; } '
                           f'QPushButton:hover {{ color: {palette.rose}; }}')

    def _elide(self) -> None:
        for button in self.rows:
            button.setText(button.fontMetrics().elidedText(button.property('fullTitle'),
                           Qt.TextElideMode.ElideRight, max(30, self.width() - 16)))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()


class ChatMessage(QWidget):
    """一条消息独立排版，更新流式正文时不重建其他历史。"""

    open_requested = Signal(str)
    ui_state_changed = Signal(object, str, object)
    form_submitted = Signal(str, object, bool)
    receipt_resizing = Signal()
    task_action_requested = Signal(str, int, str)

    def __init__(self, role: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.role: str = role
        self._content: str = ''
        self._state: str = ''
        self._sources: list[dict[str, Any]] = []
        self._steps: list[dict[str, str]] = []
        self._diagrams: list[dict[str, Any]] = []
        self._ui: dict[str, Any] | None = None
        self._active_form: dict[str, str] | None = None
        self._ui_identity: dict[str, Any] = {}
        self.receipt: ChatTaskReceipt | None = None
        self.setMinimumWidth(0)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        if role == 'user':
            layout.addStretch(1)
        self.bubble: QFrame = QFrame(self)
        self.bubble.setObjectName('chatBubble')
        self.bubble.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        if role == 'user':
            self.bubble.setMaximumWidth(570)
        inside = QVBoxLayout(self.bubble)
        inside.setContentsMargins(18, 12, 18, 12) if role == 'user' else inside.setContentsMargins(0, 0, 0, 0)
        inside.setSpacing(10)
        top = QHBoxLayout()
        self.name: CaptionLabel = CaptionLabel({'user': '你', 'assistant': '蕾米埃尔', 'system': '操作记录'}.get(role, '提示'), self)
        top.addWidget(self.name)
        self.name.setVisible(role != 'user')
        top.addStretch()
        self.state_label: CaptionLabel = CaptionLabel(self)
        top.addWidget(self.state_label)
        self.copy_button: TransparentToolButton = TransparentToolButton(FluentIcon.COPY, self)
        self.copy_button.setFixedSize(24, 24)
        self.copy_button.setToolTip('复制消息')
        self.copy_button.setAccessibleName('复制消息')
        if role != 'user':
            inside.addLayout(top)
        self.tools: ChatToolCard = ChatToolCard(self.bubble)
        inside.addWidget(self.tools)
        self.ui_content: UIContent = UIContent(self.bubble)
        self.ui_content.state_changed.connect(self._ui_state)
        self.ui_content.form_submitted.connect(self.form_submitted.emit)
        self.ui_content.open_requested.connect(self._open)
        inside.addWidget(self.ui_content)
        self.body: ChatMarkdown = ChatMarkdown(self.bubble)
        font = self.body.font()
        font.setPointSizeF(13)
        self.body.setFont(font)
        inside.addWidget(self.body)
        self.diagrams: ChatDiagrams = ChatDiagrams(self.bubble)
        inside.addWidget(self.diagrams)
        self.sources: ChatSources = ChatSources(self.bubble)
        self.sources.open_requested.connect(self.open_requested.emit)
        inside.addWidget(self.sources)
        if role == 'user':
            container = QWidget(self)
            self.user_column: QWidget = container
            container.setMaximumWidth(570)
            column = QVBoxLayout(container)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(2)
            column.addWidget(self.bubble)
            column.addWidget(self.copy_button, 0, Qt.AlignmentFlag.AlignRight)
            layout.addWidget(container, 8)
        else:
            inside.addWidget(self.copy_button, 0, Qt.AlignmentFlag.AlignLeft)
            layout.addWidget(self.bubble, 8)
        self.copy_button.clicked.connect(self._copy)
        self.body.anchorClicked.connect(self._open)
        self.apply_theme()

    def set_message(self, message: dict[str, Any]) -> None:
        content = message.get('content', '')
        state = message.get('state', 'complete')
        if self.role == 'system':
            receipt = message.get('task_receipt')
            if (self.receipt is not None and self.receipt.data is receipt
                    and (content, state) == (self._content, self._state)):
                return
            if valid_receipt(receipt):
                if self.receipt is None:
                    self.receipt = ChatTaskReceipt(self.bubble)
                    self.receipt.about_to_resize.connect(self.receipt_resizing.emit)
                    self.receipt.action_requested.connect(self.task_action_requested.emit)
                    self.bubble.layout().addWidget(self.receipt)
                    self.apply_theme()
                self.receipt.set_receipt(receipt)
                self._content, self._state = content, state
                for widget in (self.name, self.state_label, self.tools, self.ui_content, self.body,
                               self.diagrams, self.sources, self.copy_button):
                    widget.hide()
                return
            if self.receipt is not None:
                self.bubble.layout().removeWidget(self.receipt)
                self.receipt.hide()
                self.receipt.deleteLater()
                self.receipt = None
                self.name.show()
                self.state_label.show()
                self._state, self._content = '', ''
                self.apply_theme()
        sources = message.get('sources', [])
        steps = message.get('tool_steps', [])
        diagrams = message.get('diagrams', [])
        ui, active_form = message.get('ui'), message.get('active_form')
        self._ui_identity = message.get('ui_identity', {})
        if (content, state, sources, steps, diagrams, ui, active_form) == (self._content, self._state, self._sources, self._steps, self._diagrams, self._ui, self._active_form):
            return
        body_changed = content != self._content or sources != self._sources
        self._content, self._state = content, state
        self._sources = [dict(source) for source in sources]
        self._steps = [dict(step) for step in steps]
        self._diagrams = diagrams
        if ui != self._ui or active_form != self._active_form:
            self.ui_content.set_document(ui, active_form)
        self._ui, self._active_form = deepcopy(ui), deepcopy(active_form)
        self.diagrams.set_diagrams(diagrams)
        self.tools.set_steps([{key: value for key, value in step.items() if key != 'commentary'} for step in steps]
                             if self.ui_content.text_content() else steps)
        self.copy_button.setVisible(bool(content) and state != 'streaming')
        self.body.setVisible(bool(content) and not self.ui_content.contains_tail(content))
        self.state_label.setText({'error': '未完成', 'cancelled': '已停止', 'streaming': '正在回应'}.get(state, ''))
        if body_changed and self.role == 'assistant':
            safe = content
            # 来源编号变成可点引用，但只映射实际返回的来源。
            allowed = {source['id']: source['url'] for source in sources if public_url(source.get('url'))}
            safe = re.sub(r'\[(web\d+)\](?!\()', lambda match: (
                f'[{match[1]}]({allowed[match[1]]})' if match[1] in allowed else match[0]), safe)
            self.body.document().setMarkdown(safe, QTextDocument.MarkdownFeature.MarkdownDialectGitHub
                                             | QTextDocument.MarkdownFeature.MarkdownNoHTML)
            self._color_links()
        elif body_changed:
            self.body.setPlainText(content)
            if self.role == 'user':
                metrics = self.body.fontMetrics()
                width = max((metrics.horizontalAdvance(line) for line in content.splitlines()), default=0)
                self.user_column.setMaximumWidth(max(74, min(570, width + 46)))
        self.sources.set_sources(sources)
        self.body._fit()

    def _copy(self) -> None:
        texts = self.ui_content.text_content()
        if self._content and not self.ui_content.contains_tail(self._content):
            texts.append(self._content)
        QApplication.clipboard().setText('\n\n'.join(texts))
        self.copy_button.setToolTip('已复制')

    def _ui_state(self, component_id: str, state: dict[str, Any]) -> None:
        self.ui_state_changed.emit(dict(self._ui_identity), component_id, state)

    def _open(self, url: QUrl) -> None:
        if any(source['url'] == url.toString() and public_url(source['url']) for source in self._sources):
            self.open_requested.emit(url.toString())

    def _color_links(self) -> None:
        """Qt 的 Markdown 链接自带颜色，需要显式跟随当前主题。"""
        document = self.body.document()
        anchors: list[tuple[int, int]] = []
        block = document.begin()
        while block.isValid():
            fragments = block.begin()
            while not fragments.atEnd():
                fragment = fragments.fragment()
                if fragment.isValid() and fragment.charFormat().isAnchor():
                    anchors.append((fragment.position(), fragment.length()))
                fragments += 1
            block = block.next()
        style = QTextCharFormat()
        style.setForeground(QColor(skin_palette().violet))
        style.setFontUnderline(False)
        cursor = QTextCursor(document)
        for position, length in anchors:
            cursor.setPosition(position)
            cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(style)

    def apply_theme(self) -> None:
        palette = skin_palette()
        background = palette.selected if self.role == 'user' else 'transparent'
        if self.receipt is not None:
            self.receipt.apply_theme()
        elif self.role == 'system':
            background = palette.panel_top
        self.bubble.setStyleSheet(f'QFrame#chatBubble {{ background: {background}; border: none; border-radius: 20px; }}')
        self.body.setStyleSheet(f'QTextBrowser {{ background: transparent; color: {palette.text}; border: none; padding: 0; }}')
        colors = self.body.palette()
        colors.setColor(QPalette.ColorRole.Link, QColor(palette.violet))
        self.body.setPalette(colors)
        self.body.document().setDefaultStyleSheet(
            f'p {{ margin-top: 0; margin-bottom: 8px; line-height: 150%; }} a {{ color: {palette.violet}; }} '
            f'pre {{ background-color: {palette.panel_bottom}; }} code {{ font-family: Consolas; }}')
        self._color_links()
        for label in (self.name, self.state_label):
            label.setStyleSheet(f'color: {palette.muted}; background: transparent;')
        self.sources.apply_theme()
        self.tools.apply_theme()
        self.diagrams.apply_theme()
        self.ui_content.apply_theme()


class ChatTranscript(QScrollArea):
    """只追加或更新受影响的消息，用户阅读旧消息时保持滚动位置。"""

    task_action_requested = Signal(str, str, int, str)

    open_requested = Signal(str)
    ui_state_changed = Signal(object, str, object)
    form_submitted = Signal(str, object, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumSize(100, 110)
        self.setStyleSheet('QScrollArea { background: transparent; border: none; } '
                           'QScrollBar:vertical { width: 6px; margin: 0; background: transparent; } '
                           'QScrollBar::handle:vertical { background: rgba(140, 132, 155, 100); border-radius: 3px; min-height: 36px; } '
                           'QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; } '
                           'QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }')
        self.viewport().setAutoFillBackground(False)
        self.content: QWidget = QWidget(self)
        self.content.setAutoFillBackground(False)
        self.content.setStyleSheet('background: transparent;')
        self.setWidget(self.content)
        self.flow: QVBoxLayout = QVBoxLayout(self.content)
        self.flow.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        self.flow.setContentsMargins(6, 24, 14, 24)
        self.flow.setSpacing(26)
        self.older_button: QPushButton = QPushButton('加载更早的消息', self.content)
        self.flow.addWidget(self.older_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.older_button.hide()
        self.messages_layout: QVBoxLayout = QVBoxLayout()
        self.messages_layout.setSpacing(28)
        self.flow.addLayout(self.messages_layout)
        self.newer_button = QPushButton('加载后续消息', self.content)
        self.flow.addWidget(self.newer_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.newer_button.hide()
        self.newer_button.clicked.connect(self._newer)
        self.tail: QWidget = QWidget(self.content)
        self.tail_layout: QVBoxLayout = QVBoxLayout(self.tail)
        self.tail_layout.setContentsMargins(0, 0, 0, 0)
        self.tail_layout.setSpacing(12)
        self.flow.addWidget(self.tail)
        self.flow.addStretch(1)
        self.jump_button: QPushButton = QPushButton('↓  回到最新消息', self.viewport())
        self.jump_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.jump_button.setFixedSize(144, 32)
        self.jump_button.hide()
        self.jump_button.clicked.connect(self.scroll_to_latest)
        self.verticalScrollBar().valueChanged.connect(self._scroll_changed)
        self.verticalScrollBar().rangeChanged.connect(self._restore_view)
        self.content.installEventFilter(self)
        self.viewport().installEventFilter(self)
        self.verticalScrollBar().installEventFilter(self)
        self.older_button.clicked.connect(self._older)
        self._messages: list[dict[str, Any]] = []
        self._stream: str = ''
        self._live: dict[str, Any] | None = None
        self._identity: str | None = None
        self._task_actions_enabled = True
        self._start: int = 0
        self._end: int | None = None
        self.items: list[ChatMessage] = []
        self._follow: bool = True
        self._anchor: tuple[int, int] | None = None
        self._restoring: bool = False
        self._updating: bool = False
        self._restore_timer: QTimer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.timeout.connect(self._restore_view)

    def set_messages(self, messages: list[dict[str, Any]], stream: str = '', *, identity: str = '',
                     live: dict[str, Any] | None = None) -> None:
        reset = self._identity != identity
        bar = self.verticalScrollBar()
        follow = reset or (self._anchor is None and bar.maximum() - bar.value() < 48)
        self._anchor = None if follow else self._anchor or self._capture_anchor()
        self._follow = follow
        self._updating = True
        self._messages, self._stream, self._live = messages, stream, live
        if reset or self._start > len(messages):
            self._identity = identity
            self._start = max(0, len(messages) - 40)
            self._end = None
        if self._end is not None and self._end >= len(messages):
            self._end = None
        visible = messages[self._start:self._end]
        if self._end is None and (stream or live):
            visible = [*visible, {'role': 'assistant', 'content': stream, 'state': 'streaming', **(live or {})}]
        while len(self.items) > len(visible):
            item = self.items.pop()
            self.messages_layout.removeWidget(item)
            item.deleteLater()
        for index, message in enumerate(visible):
            if index < len(self.items) and self.items[index].role != message.get('role'):
                old = self.items.pop(index)
                self.messages_layout.removeWidget(old)
                old.deleteLater()
                item = ChatMessage(message.get('role', 'system'), self.content)
                item.open_requested.connect(self.open_requested.emit)
                item.receipt_resizing.connect(self._hold_position)
                item.task_action_requested.connect(self._request_action)
                item.ui_state_changed.connect(self._ui_state_changed)
                item.form_submitted.connect(self.form_submitted.emit)
                self.items.insert(index, item)
                self.messages_layout.insertWidget(index, item)
            if index == len(self.items):
                item = ChatMessage(message.get('role', 'system'), self.content)
                item.open_requested.connect(self.open_requested.emit)
                item.receipt_resizing.connect(self._hold_position)
                item.task_action_requested.connect(self._request_action)
                item.ui_state_changed.connect(self._ui_state_changed)
                item.form_submitted.connect(self.form_submitted.emit)
                self.items.append(item)
                self.messages_layout.addWidget(item)
            account, _, conversation_id = identity.partition(':')
            ui = message.get('ui')
            context = {'account': int(account) if account.isdecimal() else -1,
                       'conversation_id': conversation_id,
                       'response_id': ui.get('response_id') if isinstance(ui, dict) else None}
            self.items[index].set_message({**message, 'ui_identity': context})
            if self.items[index].receipt is not None:
                self.items[index].receipt.set_actions_enabled(self._task_actions_enabled)
        self.older_button.setVisible(self._start > 0)
        self.newer_button.setVisible(self._end is not None)
        self._updating = False
        self._restore_timer.start(0)

    def latest_receipt_index(self) -> int | None:
        """只定位本会话中通过校验的系统记录，忽略模型提供的同名字段。"""
        for index in range(len(self._messages) - 1, -1, -1):
            message = self._messages[index]
            if message.get('role') == 'system' and valid_receipt(message.get('task_receipt')):
                return index
        return None

    def reveal_receipt(self) -> None:
        index = self.latest_receipt_index()
        if index is None:
            return
        if index < self._start or (self._end is not None and index >= self._end):
            # 直接定位久远的任务时只构建一页，避免在 GUI 线程一次创建几百条消息。
            self._start = index
            self._end = index + 40
            self.set_messages(self._messages, self._stream, identity=self._identity or '', live=self._live)
        receipt = self.items[index - self._start].receipt
        if receipt is None:
            return
        if receipt.data['tasks']:
            receipt.toggle.setChecked(True)
        self._follow = False
        self._anchor = (index, 0)
        self._restore_timer.start(0)

    def _request_action(self, request_id: str, index: int, action: str) -> None:
        if self._identity and self._task_actions_enabled:
            self.task_action_requested.emit(self._identity, request_id, index, action)

    def set_task_actions_enabled(self, enabled: bool) -> None:
        self._task_actions_enabled = enabled
        for item in self.items:
            if item.receipt is not None:
                item.receipt.set_actions_enabled(enabled)

    def update_receipt(self, message: dict[str, Any]) -> None:
        """进度只更新对应消息，保留输入框、历史阅读位置及其他正文。"""
        receipt = message.get('task_receipt')
        if message.get('role') != 'system' or not valid_receipt(receipt):
            return
        for item in self.items:
            if item.receipt is not None and item.receipt.data['request_id'] == receipt['request_id']:
                if not self._follow:
                    self._hold_position()
                item.set_message(message)
                self._restore_timer.start(0)
                return

    def _hold_position(self) -> None:
        self._follow = False
        self._anchor = self._capture_anchor()
        self._restore_timer.start(0)

    def _ui_state_changed(self, identity: dict[str, Any], component_id: str, state: dict[str, Any]) -> None:
        """局部交互固定当前阅读锚点，即使原来正好停在底部也不自动下跳。"""
        self._hold_position()
        self.ui_state_changed.emit(identity, component_id, state)

    def toPlainText(self) -> str:
        """供选择复制和辅助技术使用的完整可见会话文本。"""
        texts: list[str] = []
        for item in self.items:
            if isinstance(item._ui, dict):
                texts.extend(item.ui_content.text_content())
                if not item.ui_content.contains_tail(item._content):
                    texts.append(item._content)
            else:
                texts.extend(step.get('commentary', '') for step in item._steps)
                texts.append(item._content)
        return '\n\n'.join(text for text in texts if text)

    def _older(self) -> None:
        self._anchor = self._capture_anchor()
        self._follow = False
        self._start = max(0, self._start - 40)
        self.set_messages(self._messages, self._stream, identity=self._identity or '', live=self._live)

    def _newer(self) -> None:
        if self._end is not None:
            self._hold_position()
            self._end += 40
            self.set_messages(self._messages, self._stream, identity=self._identity or '', live=self._live)

    def scroll_to_latest(self) -> None:
        if self._end is not None:
            self._end = None
            self._start = max(0, len(self._messages) - 40)
            self.set_messages(self._messages, self._stream, identity=self._identity or '', live=self._live)
        self._anchor = None
        self._follow = True
        self._restore_view()

    def reveal_interaction(self) -> None:
        """新问题或确认出现时，把可操作卡片带入视野。"""
        self.scroll_to_latest()

    def _capture_anchor(self) -> tuple[int, int] | None:
        position = self.verticalScrollBar().value()
        for index, item in enumerate(self.items):
            if item.y() + item.height() > position:
                return self._start + index, position - item.y()
        return None

    def _restore_view(self, minimum: int = 0, maximum: int = 0) -> None:
        """文档与布局每次改变高度时继续恢复，不依赖固定延时。"""
        if self._updating or self._restoring:
            return
        bar = self.verticalScrollBar()
        self._restoring = True
        if self._follow:
            bar.setValue(bar.maximum())
        elif self._anchor:
            index, offset = self._anchor
            relative = index - self._start
            if 0 <= relative < len(self.items):
                bar.setValue(self.items[relative].y() + offset)
        self._restoring = False
        self._jump_visibility()

    def _scroll_changed(self) -> None:
        if not self._restoring and not self._updating and self._anchor is None:
            bar = self.verticalScrollBar()
            self._follow = bar.maximum() - bar.value() < 48
        self._jump_visibility()

    def eventFilter(self, watched: QWidget, event: QEvent) -> bool:
        if hasattr(self, '_restore_timer'):
            if watched == self.content and event.type() == QEvent.Type.LayoutRequest:
                self._restore_timer.start(0)
            elif watched in (self.viewport(), self.verticalScrollBar()) and event.type() in (
                    QEvent.Type.Wheel, QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress):
                self._anchor = None
        return super().eventFilter(watched, event)

    def _jump_visibility(self) -> None:
        bar = self.verticalScrollBar()
        self.jump_button.setVisible(self._end is not None or bar.maximum() - bar.value() > 80)
        self.jump_button.raise_()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.jump_button.move(max(0, (self.viewport().width() - self.jump_button.width()) // 2),
                              max(0, self.viewport().height() - 44))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, 'items'):
            for item in self.items:
                item.apply_theme()
