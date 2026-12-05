"""主窗口与桌宠共用的对话页；消息、工具和用户决定在同一对话流中呈现。"""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QResizeEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QPlainTextEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon,
    MessageBox,
    PasswordLineEdit,
    PrimaryPushButton,
    PushButton,
    SwitchButton,
    TitleLabel,
    TransparentToolButton,
    qconfig,
)

from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.ai.web_tools import public_url
from zzz_od.gui.widgets.chat_history import ChatHistory
from zzz_od.gui.widgets.chat_message import (
    ChatActionButton,
    ChatAvatar,
    ChatComposer,
    ChatTranscript,
)
from zzz_od.gui.widgets.chat_prompt_card import ChatPromptDeck
from zzz_od.gui.widgets.chat_question_card import ChatQuestionCard
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_theme import (
    apply_control_skin,
    apply_primary_skin,
    skin_palette,
)

if TYPE_CHECKING:
    from zzz_od.gui.services.chat_controller import ChatController
    from zzz_od.gui.widgets.miyoushe_dialog import MiyousheDialog


class RemielleChatInterface(BaseInterface):
    """只负责呈现控制器状态，不自行执行网络或游戏操作。"""

    MODELS: list[tuple[str, str]] = [('V4', 'v4'), ('V4 Pro', 'v4-pro')]
    INTENSITIES: list[tuple[str, str]] = [
        ('从容应答 · 日常问题，轻快回应', 'none'), ('微光共鸣 · 多想一步，再告诉你', 'low'),
        ('羽翼展开 · 梳理线索，认真推敲', 'high'), ('结使化 · 深入分析，解开难题', 'max'),
    ]

    def __init__(self, controller: ChatController, parent: QWidget | None = None) -> None:
        super().__init__('chat_interface', '蕾米埃尔', FluentIcon.CHAT, parent)
        self.controller: ChatController = controller
        self._stream: str = ''
        self._drafts: dict[str, str] = {}
        self._conversation_key: str = ''
        self._account: int = getattr(controller, 'account_id', 0)
        self._sidebar_manual: bool = False
        self.miyoushe_dialog: MiyousheDialog | None = None
        self._stream_timer: QTimer = QTimer(self)
        self._stream_timer.setSingleShot(True)
        self._stream_timer.setInterval(32)
        self._stream_timer.timeout.connect(self._flush_stream)
        root = QHBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.setSpacing(16)
        self.history_panel: ChatHistory = ChatHistory(self)
        root.addWidget(self.history_panel)
        self.main: QFrame = QFrame(self)
        self.main.setObjectName('chatMain')
        root.addWidget(self.main, 1)
        layout = QVBoxLayout(self.main)
        layout.setContentsMargins(16, 0, 0, 0)
        layout.setSpacing(10)
        header = QHBoxLayout()
        header.setSpacing(12)
        self.history_button: TransparentToolButton = TransparentToolButton(FluentIcon.MENU, self.main)
        self.history_button.setToolTip('展开或收起对话历史')
        self.history_button.setAccessibleName('切换对话历史侧栏')
        self.history_button.setFixedSize(32, 32)
        self.history_button.clicked.connect(self._toggle_sidebar)
        header.addWidget(self.history_button)
        self.header_avatar: ChatAvatar = ChatAvatar(self.main, 32)
        header.addWidget(self.header_avatar)
        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(BodyLabel('蕾米埃尔', self))
        self.model_status: CaptionLabel = CaptionLabel(self)
        heading.addWidget(self.model_status)
        header.addLayout(heading, 1)
        self.new_button: TransparentToolButton = TransparentToolButton(FluentIcon.ADD, self)
        self.new_button.setToolTip('新对话')
        self.new_button.setAccessibleName('新对话')
        self.new_button.setFixedSize(32, 32)
        self.settings_button: TransparentToolButton = TransparentToolButton(FluentIcon.SETTING, self)
        self.settings_button.setToolTip('对话设置')
        self.settings_button.setAccessibleName('对话设置')
        self.settings_button.setFixedSize(36, 36)
        header.addWidget(self.new_button)
        self.miyoushe_button: TransparentToolButton = TransparentToolButton(FluentIcon.PEOPLE, self)
        self.miyoushe_button.setFixedSize(32, 32)
        self.miyoushe_button.setToolTip('米游社扫码与游戏便笺')
        self.miyoushe_button.setAccessibleName('米游社扫码与游戏便笺')
        self.miyoushe_button.setEnabled(getattr(controller, 'miyoushe', None) is not None)
        self.miyoushe_button.clicked.connect(self._show_miyoushe)
        header.addWidget(self.miyoushe_button)
        header.addWidget(self.settings_button)
        self.delete_button: TransparentToolButton = TransparentToolButton(FluentIcon.DELETE, self)
        self.delete_button.setToolTip('删除当前对话')
        self.delete_button.setAccessibleName('删除当前对话')
        self.delete_button.setFixedSize(32, 32)
        header.addWidget(self.delete_button)
        layout.addLayout(header)
        self.column: QWidget = QWidget(self.main)
        self.column.setMaximumWidth(860)
        column_layout = QVBoxLayout(self.column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setSpacing(10)
        centered = QHBoxLayout()
        centered.setContentsMargins(0, 0, 0, 0)
        centered.addStretch(1)
        centered.addWidget(self.column, 20)
        centered.addStretch(1)
        layout.addLayout(centered, 1)
        self._build_settings()
        self.history_stack: QStackedWidget = QStackedWidget(self)
        self.welcome: QWidget = QWidget(self)
        welcome = QVBoxLayout(self.welcome)
        welcome.setContentsMargins(18, 20, 18, 20)
        welcome.setSpacing(12)
        welcome.addStretch(2)
        welcome.addWidget(ChatAvatar(self.welcome, 64), 0, Qt.AlignmentFlag.AlignHCenter)
        greeting = TitleLabel('又见面了，好好市民。', self.welcome)
        greeting.setWordWrap(True)
        greeting.setAlignment(Qt.AlignmentFlag.AlignCenter)
        welcome.addWidget(greeting)
        introduction = BodyLabel('今天的问答游戏，由你先出题。', self.welcome)
        introduction.setWordWrap(True)
        introduction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        welcome.addWidget(introduction)
        welcome.addSpacing(12)
        self.prompt_deck: ChatPromptDeck = ChatPromptDeck(self.welcome)
        self.prompt_deck.prompt_requested.connect(self._fill_prompt)
        self.prompt_buttons: list[PushButton] = self.prompt_deck.buttons
        welcome.addWidget(self.prompt_deck)
        welcome.addStretch(3)
        self.transcript: ChatTranscript = ChatTranscript(self)
        self.transcript.open_requested.connect(self._open_source)
        self.history_stack.addWidget(self.welcome)
        self.history_stack.addWidget(self.transcript)
        column_layout.addWidget(self.history_stack, 1)
        self.question_card: ChatQuestionCard = ChatQuestionCard(self.transcript.tail)
        self.question_card.answered.connect(self._answer_question)
        self.question_card.skipped.connect(controller.skip_question)
        self.transcript.tail_layout.addWidget(self.question_card)
        self._build_approval()
        self.activity_label: CaptionLabel = CaptionLabel(self)
        self.activity_label.setWordWrap(True)
        self.activity_label.setMaximumHeight(42)
        self.activity_label.setTextFormat(Qt.TextFormat.PlainText)
        column_layout.addWidget(self.activity_label)
        self.composer: QFrame = QFrame(self)
        self.composer.setObjectName('chatComposer')
        compose = QVBoxLayout(self.composer)
        compose.setContentsMargins(14, 8, 10, 10)
        compose.setSpacing(4)
        self.input: ChatComposer = ChatComposer(self.composer)
        self.input.setPlaceholderText('给蕾米埃尔发消息')
        self.input.setFixedHeight(60)
        compose.addWidget(self.input)
        actions = QHBoxLayout()
        self.search_chip: PushButton = PushButton('联网已开启', self.composer)
        self.intensity_chip: PushButton = PushButton('羽翼展开', self.composer)
        for chip in (self.search_chip, self.intensity_chip):
            chip.setFixedHeight(28)
            chip.setMinimumWidth(88)
            chip.clicked.connect(self._show_settings)
            actions.addWidget(chip)
        actions.addStretch(1)
        self.stop_button: ChatActionButton = ChatActionButton(self.composer, stop=True)
        self.send_button: ChatActionButton = ChatActionButton(self.composer)
        actions.addWidget(self.stop_button)
        actions.addWidget(self.send_button)
        compose.addLayout(actions)
        column_layout.addWidget(self.composer)
        self.input_hint: CaptionLabel = CaptionLabel('', self)
        self.input.setToolTip('Enter 发送 · Shift+Enter 换行')
        self.send_button.setToolTip('发送消息（Enter）。任务操作会先向你确认。')
        self.input_hint.setWordWrap(True)
        self.input_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column_layout.addWidget(self.input_hint)
        self.setup_button: PushButton = PushButton('连接 DeepSeek，开始对话', self.welcome)
        self.setup_button.clicked.connect(self._show_settings)
        welcome.insertWidget(welcome.count() - 1, self.setup_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.settings_button.clicked.connect(self._show_settings)
        self.new_button.clicked.connect(controller.new_conversation)
        self.delete_button.clicked.connect(self._delete_conversation)
        self.history_panel.selected.connect(self._select_conversation)
        self.history_panel.new_requested.connect(controller.new_conversation)
        self.save_button.clicked.connect(self._save_settings)
        self.delete_key_button.clicked.connect(self._delete_key)
        self.send_button.clicked.connect(self._send)
        self.input.submitted.connect(self._send)
        self.input.textChanged.connect(self._update_send)
        self.stop_button.clicked.connect(controller.cancel)
        self.approve_button.clicked.connect(lambda: self._approve(True))
        self.reject_button.clicked.connect(lambda: self._approve(False))
        controller.changed.connect(self.refresh)
        controller.delta.connect(self._delta)
        controller.stream_reset.connect(self._reset_stream)
        controller.activity.connect(self._activity)
        controller.error.connect(self._show_error)
        controller.busy_changed.connect(self._busy)
        controller.approval_requested.connect(lambda _: self._approval())
        controller.question_requested.connect(lambda _: self._question())
        controller.sources_changed.connect(self._sources)
        controller.tool_steps_changed.connect(self._tools)
        qconfig.themeChangedFinished.connect(self._apply_theme)
        apply_control_skin(self)
        self._apply_theme()
        self.refresh()

    def _toggle_sidebar(self) -> None:
        self._sidebar_manual = True
        self.history_panel.setVisible(self.history_panel.isHidden())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if hasattr(self, 'history_panel') and not self._sidebar_manual:
            self.history_panel.setVisible(self.width() >= 920)

    def _build_settings(self) -> None:
        self.settings_panel: QDialog = QDialog(self)
        self.settings_panel.setWindowTitle('对话设置 · 蕾米埃尔')
        self.settings_panel.setMinimumWidth(520)
        self.settings_panel.resize(580, 430)
        settings = QVBoxLayout(self.settings_panel)
        settings.setContentsMargins(26, 24, 26, 24)
        settings.setSpacing(14)
        settings.addWidget(TitleLabel('对话设置', self.settings_panel))
        self.model_combo: ComboBox = ComboBox(self.settings_panel)
        self.intensity_combo: ComboBox = ComboBox(self.settings_panel)
        for title, value in self.MODELS:
            self.model_combo.addItem(title, userData=value)
        for title, value in self.INTENSITIES:
            self.intensity_combo.addItem(title, userData=value)
        for label, control in (('DeepSeek 模型', self.model_combo), ('结使化程度', self.intensity_combo)):
            row = QHBoxLayout()
            row.addWidget(BodyLabel(label, self.settings_panel))
            row.addWidget(control, 1)
            settings.addLayout(row)
        search = QHBoxLayout()
        self.web_search_switch: SwitchButton = SwitchButton(self.settings_panel)
        self.web_search_switch.setOnText('已开启')
        self.web_search_switch.setOffText('已关闭')
        search.addWidget(BodyLabel('联网搜索', self.settings_panel), 1)
        search.addWidget(self.web_search_switch)
        settings.addLayout(search)
        search_note = CaptionLabel('搜索与网页读取使用 DeepSeek 服务，按供应商规则计费。', self.settings_panel)
        search_note.setWordWrap(True)
        settings.addWidget(search_note)
        self.key_input: PasswordLineEdit = PasswordLineEdit(self.settings_panel)
        self.key_input.setPlaceholderText('DeepSeek 密钥（留空保留已存密钥）')
        settings.addWidget(self.key_input)
        self.key_status: CaptionLabel = CaptionLabel(self.settings_panel)
        settings.addWidget(self.key_status)
        privacy = CaptionLabel('对话保存在本机。发送消息时，正文和必要的账号记录会交给 DeepSeek；密钥由 Windows 加密保存。', self.settings_panel)
        privacy.setWordWrap(True)
        settings.addWidget(privacy)
        settings.addStretch()
        buttons = QHBoxLayout()
        self.delete_key_button: PushButton = PushButton('删除密钥', self.settings_panel)
        self.save_button: PrimaryPushButton = PrimaryPushButton('保存设置', self.settings_panel)
        apply_primary_skin(self.save_button)
        buttons.addWidget(self.delete_key_button)
        buttons.addStretch()
        close = PushButton('关闭', self.settings_panel)
        close.clicked.connect(self.settings_panel.hide)
        buttons.addWidget(close)
        buttons.addWidget(self.save_button)
        settings.addLayout(buttons)
        self.settings_panel.hide()

    def _build_approval(self) -> None:
        self.approval_card: RemielleCard = RemielleCard(self.transcript.tail, tone='gold')
        approval = QVBoxLayout(self.approval_card)
        approval.setContentsMargins(18, 16, 18, 16)
        approval.addWidget(CaptionLabel('请核对这次操作', self.approval_card))
        self.approval_title: BodyLabel = BodyLabel(self.approval_card)
        self.approval_title.setTextFormat(Qt.TextFormat.PlainText)
        self.approval_title.setWordWrap(True)
        self.approval_details: QPlainTextEdit = QPlainTextEdit(self.approval_card)
        self.approval_details.setReadOnly(True)
        self.approval_details.setFixedHeight(112)
        approval.addWidget(self.approval_title)
        approval.addWidget(self.approval_details)
        note = CaptionLabel('只有你确认后，才会交给小助手执行。', self.approval_card)
        note.setWordWrap(True)
        approval.addWidget(note)
        buttons = QHBoxLayout()
        self.approve_button: PrimaryPushButton = PrimaryPushButton('确认执行', self.approval_card)
        apply_primary_skin(self.approve_button)
        self.reject_button: PushButton = PushButton('这次不执行', self.approval_card)
        buttons.addStretch()
        buttons.addWidget(self.reject_button)
        buttons.addWidget(self.approve_button)
        approval.addLayout(buttons)
        self.transcript.tail_layout.addWidget(self.approval_card)
        self.approval_card.hide()

    def _apply_theme(self) -> None:
        palette = skin_palette()
        self.setStyleSheet('#chat_interface { background: transparent; }')
        self.main.setStyleSheet('QFrame#chatMain { background: transparent; border: none; }')
        self.composer.setStyleSheet('QFrame#chatComposer { '
                                   f'background: {palette.panel_top}; '
                                   f'border: 1px solid {palette.edge}; border-radius: 20px; }}')
        for chip in (self.search_chip, self.intensity_chip):
            chip.setStyleSheet(f'PushButton {{ color: {palette.muted}; background: {palette.panel_bottom}; '
                              f'border: none; border-radius: 14px; padding: 2px 8px; }} '
                              f'PushButton:hover {{ background: {palette.hover}; color: {palette.violet}; }} '
                              f'PushButton:focus {{ border: 2px solid {palette.violet}; }}')
        self.send_button.update()
        self.stop_button.update()
        self.history_panel.apply_theme()
        self.settings_panel.setStyleSheet(f'QDialog {{ background: {palette.panel_top}; }}')
        self.approval_details.setStyleSheet(f'QPlainTextEdit {{ background: {palette.panel_top}; color: {palette.text}; '
                                           f'border: 1px solid {palette.edge}; border-radius: 8px; padding: 8px; }}')
        self.input.setStyleSheet(f'QTextEdit {{ background: transparent; color: {palette.text}; border: none; padding: 4px; }}')
        self.activity_label.setStyleSheet(f'color: {palette.muted};')
        self.input_hint.setTextColor(palette.muted, palette.muted)
        self.question_card.apply_theme()
        for item in self.transcript.items:
            item.apply_theme()

    def on_interface_shown(self) -> None:
        self.controller.reload()

    def _activity(self, text: str, *, is_error: bool | None = None) -> None:
        self.activity_label.setText(text)
        self.activity_label.setToolTip(text)
        error = getattr(self.controller, 'status_is_error', False) if is_error is None else is_error
        self.activity_label.setVisible(bool(text) and (self.controller.busy or error))

    def _show_error(self, text: str) -> None:
        self._activity(text, is_error=True)

    def _show_settings(self) -> None:
        self.settings_panel.show()
        self.settings_panel.raise_()
        self.settings_panel.activateWindow()

    def _show_miyoushe(self) -> None:
        from zzz_od.gui.widgets.miyoushe_dialog import MiyousheDialog
        if self.miyoushe_dialog is None:
            self.miyoushe_dialog = MiyousheDialog(self.controller.miyoushe, self)
        self.controller.miyoushe.reload()
        self.miyoushe_dialog.show()
        self.miyoushe_dialog.raise_()
        self.miyoushe_dialog.activateWindow()

    def _fill_prompt(self, text: str) -> None:
        self.input.setPlainText(text)
        self.input.setFocus()

    def _send(self) -> None:
        text = self.input.toPlainText().strip()
        if text and not self.controller.busy and self.controller.send(text):
            self.input.clear()

    def _save_settings(self) -> None:
        if self.controller.save_settings(self.model_combo.currentData(), self.intensity_combo.currentData(),
                                         self.key_input.text().strip() or None,
                                         web_search=self.web_search_switch.isChecked()):
            self.key_input.clear()
            self.key_status.setText('设置已保存')
            self.refresh()

    def _delete_key(self) -> None:
        if MessageBox('删除密钥', '删除本机保存的 DeepSeek 密钥？', self.window()).exec():
            self.controller.delete_key()
            self.key_input.clear()
            self.refresh()

    def _delete_conversation(self) -> None:
        if MessageBox('删除对话', '将永久删除当前对话的本地记录，是否继续？', self.window()).exec():
            self.controller.delete_conversation()

    def _select_conversation(self, value: str) -> None:
        if value and value != self.controller.current_conversation_id and not self.controller.busy:
            self.controller.select_conversation(value)

    def _approve(self, accepted: bool) -> None:
        pending = self.controller.pending_approval
        if pending:
            self.approve_button.setEnabled(False)
            self.reject_button.setEnabled(False)
            self.controller.approve(pending['id'], accepted)

    def _approval(self) -> None:
        pending = self.controller.pending_approval
        changed = self.approval_card.isHidden() and bool(pending)
        self.approval_card.setVisible(bool(pending))
        if pending:
            self.approval_title.setText(pending['title'])
            self.approval_details.setPlainText(pending['details'])
            self.approve_button.setEnabled(True)
            self.reject_button.setEnabled(True)
        self._composer_visibility()
        if changed:
            self.history_stack.setCurrentWidget(self.transcript)
            self.transcript.reveal_interaction()

    def _busy(self, busy: bool) -> None:
        for widget in (self.history_panel, self.new_button, self.settings_panel, self.settings_button):
            widget.setEnabled(not busy)
        if busy:
            self.settings_panel.hide()
        self.delete_button.setEnabled(not busy and bool(self.controller.conversations))
        self._update_send()
        self.send_button.setVisible(not busy)
        self.stop_button.setEnabled(busy)
        self.stop_button.setVisible(busy)
        self._composer_visibility()

    def _answer_question(self, request_id: str, choice_id: str | None, text: str) -> None:
        if not self.controller.answer_question(request_id, choice_id, text):
            self.question_card.retry_submission(request_id)

    def _question(self) -> None:
        pending = self.controller.pending_question
        changed = self.question_card.isHidden() and bool(pending)
        self.question_card.set_question(pending)
        self._composer_visibility()
        if changed:
            self.history_stack.setCurrentWidget(self.transcript)
            self.transcript.reveal_interaction()

    def _composer_visibility(self) -> None:
        pending = self.controller.pending_question is not None or self.controller.pending_approval is not None
        self.input.setVisible(not pending)
        self.input_hint.setText('请先处理上方的问题或操作' if pending else '')
        self.input_hint.setVisible(pending)
        self._update_send()

    def _update_send(self) -> None:
        pending = self.controller.pending_question is not None or self.controller.pending_approval is not None
        self.send_button.setEnabled(not self.controller.busy and not pending and bool(self.input.toPlainText().strip()))

    def _sources(self) -> None:
        self._render_messages()

    def _tools(self) -> None:
        self._render_messages()

    def _open_source(self, url: str) -> None:
        if public_url(url) and not QDesktopServices.openUrl(QUrl(url)):
            self._show_error('无法打开浏览器，可从来源按钮的提示中复制地址。')

    def _render_messages(self) -> None:
        live = {'tool_steps': self.controller.tool_steps, 'sources': self.controller.sources} if self.controller.busy else None
        self.transcript.set_messages(self.controller.messages, self._stream, identity=self._conversation_key, live=live)
        active = self.controller.messages or self._stream or self.controller.busy or self.controller.pending_question or self.controller.pending_approval
        self.history_stack.setCurrentWidget(self.transcript if active else self.welcome)
        self.header_avatar.setVisible(bool(active))

    def _delta(self, text: str) -> None:
        self._stream += text
        if not self._stream_timer.isActive():
            self._stream_timer.start()

    def _flush_stream(self) -> None:
        self._stream_timer.stop()
        self._render_messages()

    def _reset_stream(self) -> None:
        self._stream_timer.stop()
        self._stream = ''
        self._render_messages()

    def refresh(self) -> None:
        account = getattr(self.controller, 'account_id', 0)
        key = f'{account}:{self.controller.current_conversation_id}'
        if key != self._conversation_key:
            if account == self._account and self._conversation_key:
                self._drafts[self._conversation_key] = self.input.toPlainText()
            elif account != self._account:
                self._drafts.clear()
            self.input.setPlainText(self._drafts.get(key, ''))
            self._account, self._conversation_key = account, key
        self._stream = self.controller.streaming_text
        self._stream_timer.stop()
        self.history_panel.set_conversations(self.controller.conversations, self.controller.current_conversation_id)
        settings = self.controller.settings
        self.model_combo.setCurrentIndex(self.model_combo.findData(settings['model']))
        self.intensity_combo.setCurrentIndex(self.intensity_combo.findData(settings['intensity']))
        self.web_search_switch.setChecked(settings['web_search'])
        self.key_status.setText('密钥已保存在本机' if settings['has_key'] else '先保存 DeepSeek 密钥，即可开始对话')
        self.setup_button.setVisible(not settings['has_key'])
        model = {value: title for title, value in self.MODELS}[settings['model']]
        intensity = next(title.split(' · ')[0] for title, value in self.INTENSITIES if value == settings['intensity'])
        self.model_status.setText(f'{model}  ·  {intensity}  ·  联网{"已开启" if settings["web_search"] else "已关闭"}')
        self.search_chip.setText(f'联网{"已开启" if settings["web_search"] else "已关闭"}')
        self.intensity_chip.setText(intensity)
        self._activity(self.controller.status_text)
        self._render_messages()
        self._approval()
        self._question()
        self._sources()
        self._tools()
        self._busy(self.controller.busy)
