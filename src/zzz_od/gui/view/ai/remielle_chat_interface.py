"""根据控制器快照绘制原生对话页；页面不执行网络请求。"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from zzz_od.gui.services.chat_controller import ChatController
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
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
    TextEdit,
    TitleLabel,
    qconfig,
)

from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.ai.web_tools import public_url
from zzz_od.gui.widgets.chat_combo_box import ChatComboBox
from zzz_od.gui.widgets.chat_question_card import ChatQuestionCard
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_theme import apply_primary_skin, skin_palette


class RemielleChatInterface(BaseInterface):
    """承载角色对话、会话设置及具体工具操作确认。"""
    MODELS: list[tuple[str, str]] = [('V4', 'v4'), ('V4 Pro', 'v4-pro')]
    INTENSITIES: list[tuple[str, str]] = [('从容应答 · 日常问题，轻快回应', 'none'),
                   ('微光共鸣 · 多想一步，再告诉你', 'low'),
                   ('羽翼展开 · 梳理线索，认真推敲', 'high'),
                   ('结使化 · 深入分析，解开难题', 'max')]

    def __init__(self, controller: ChatController, parent: QWidget | None = None) -> None:
        super().__init__('chat_interface', '蕾米埃尔', FluentIcon.CHAT, parent)
        self.controller: ChatController = controller
        self._stream: str = ''
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.addWidget(TitleLabel('蕾米埃尔', self))
        notice = CaptionLabel('消息与当前账号的必要记录将发送至 DeepSeek；对话保存在本机。', self)
        notice.setWordWrap(True)
        layout.addWidget(notice)
        row = QHBoxLayout()
        self.conversation_combo: ChatComboBox = ChatComboBox(self)
        self.new_button: PushButton = PushButton('新对话', self)
        self.delete_button: PushButton = PushButton('删除', self)
        self.settings_button: PushButton = PushButton('对话设置', self)
        row.addWidget(self.conversation_combo, 1)
        for button in (self.new_button, self.delete_button, self.settings_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.settings_panel: RemielleCard = RemielleCard(self)
        settings = QVBoxLayout(self.settings_panel)
        choices = QHBoxLayout()
        self.model_combo: ComboBox = ComboBox(self)
        self.intensity_combo: ComboBox = ComboBox(self)
        for title, value in self.MODELS:
            self.model_combo.addItem(title, userData=value)
        for title, value in self.INTENSITIES:
            self.intensity_combo.addItem(title, userData=value)
        choices.addWidget(BodyLabel('模型', self))
        choices.addWidget(self.model_combo)
        choices.addWidget(BodyLabel('结使化程度', self))
        choices.addWidget(self.intensity_combo, 1)
        settings.addLayout(choices)
        search = QHBoxLayout()
        self.web_search_switch: SwitchButton = SwitchButton(self)
        self.web_search_switch.setOnText('已开启')
        self.web_search_switch.setOffText('已关闭')
        search.addWidget(BodyLabel('联网搜索', self))
        search.addWidget(self.web_search_switch)
        search_note = CaptionLabel('使用 DeepSeek 搜索与网页读取，按供应商规则计费', self)
        search_note.setWordWrap(True)
        search.addWidget(search_note, 1)
        settings.addLayout(search)
        keys = QHBoxLayout()
        self.key_input: PasswordLineEdit = PasswordLineEdit(self)
        self.key_input.setPlaceholderText('输入 DeepSeek 密钥（留空保留已存密钥）')
        self.save_button: PushButton = PushButton('保存设置', self)
        self.delete_key_button: PushButton = PushButton('删除密钥', self)
        keys.addWidget(self.key_input, 1)
        keys.addWidget(self.save_button)
        keys.addWidget(self.delete_key_button)
        settings.addLayout(keys)
        self.key_status: CaptionLabel = CaptionLabel(self)
        settings.addWidget(self.key_status)
        layout.addWidget(self.settings_panel)
        self.settings_panel.hide()
        self.transcript: QPlainTextEdit = QPlainTextEdit(self)
        self.transcript.setReadOnly(True)
        self.transcript.setMinimumHeight(110)
        self.history_stack: QStackedWidget = QStackedWidget(self)
        self.welcome: RemielleCard = RemielleCard(self, hero=True, tone='violet')
        welcome_layout = QVBoxLayout(self.welcome)
        welcome_layout.setContentsMargins(24, 20, 24, 20)
        welcome_layout.addStretch()
        greeting = TitleLabel('亲爱的，我在。', self.welcome)
        greeting.setAlignment(Qt.AlignmentFlag.AlignCenter)
        welcome_layout.addWidget(greeting)
        introduction = BodyLabel('聊聊今天的事，也可以让我帮你查看任务、整理定时计划。', self.welcome)
        introduction.setWordWrap(True)
        introduction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        welcome_layout.addWidget(introduction)
        prompts = QHBoxLayout()
        self.prompt_buttons: list[PushButton] = []
        for label, text in (('看看今日任务', '帮我看看今天的任务记录'),
                            ('整理定时计划', '帮我整理一个每天运行日常的定时计划，先和我确认时间'),
                            ('随便聊聊', '蕾米埃尔，今天过得怎么样？')):
            button = PushButton(label, self.welcome)
            button.clicked.connect(lambda checked=False, value=text: self._fill_prompt(value))
            self.prompt_buttons.append(button)
            prompts.addWidget(button)
        welcome_layout.addSpacing(12)
        welcome_layout.addLayout(prompts)
        welcome_layout.addStretch()
        self.history_stack.addWidget(self.welcome)
        self.history_stack.addWidget(self.transcript)
        layout.addWidget(self.history_stack, 1)
        self.sources_card: RemielleCard = RemielleCard(self)
        sources = QHBoxLayout(self.sources_card)
        sources.setContentsMargins(12, 6, 12, 6)
        self.source_label: CaptionLabel = CaptionLabel('检索来源', self)
        self.source_combo: ChatComboBox = ChatComboBox(self)
        self.source_combo.setMinimumWidth(100)
        self.open_source_button: PushButton = PushButton('打开来源', self)
        sources.addWidget(self.source_label)
        sources.addWidget(self.source_combo, 1)
        sources.addWidget(self.open_source_button)
        layout.addWidget(self.sources_card)
        self.question_card: ChatQuestionCard = ChatQuestionCard(self)
        self.question_card.answered.connect(self._answer_question)
        self.question_card.skipped.connect(controller.skip_question)
        layout.addWidget(self.question_card)
        self.approval_card: RemielleCard = RemielleCard(self)
        approval = QVBoxLayout(self.approval_card)
        self.approval_title: BodyLabel = BodyLabel(self)
        self.approval_title.setTextFormat(Qt.TextFormat.PlainText)
        self.approval_details: QPlainTextEdit = QPlainTextEdit(self)
        self.approval_details.setReadOnly(True)
        self.approval_details.setFixedHeight(80)
        approval.addWidget(self.approval_title)
        approval.addWidget(self.approval_details)
        buttons = QHBoxLayout()
        self.approve_button: PushButton = PushButton('确认执行', self)
        self.reject_button: PushButton = PushButton('拒绝', self)
        buttons.addStretch()
        buttons.addWidget(self.reject_button)
        buttons.addWidget(self.approve_button)
        approval.addLayout(buttons)
        layout.addWidget(self.approval_card)
        self.activity_label: CaptionLabel = CaptionLabel(self)
        self.activity_label.setTextFormat(Qt.TextFormat.PlainText)
        self.activity_label.setWordWrap(True)
        layout.addWidget(self.activity_label)
        self.input: TextEdit = TextEdit(self)
        self.input.setPlaceholderText('想聊点什么，或需要我帮你查看任务？')
        self.input.setFixedHeight(72)
        layout.addWidget(self.input)
        actions = QHBoxLayout()
        actions.addStretch()
        self.stop_button: PushButton = PushButton('停止生成', self)
        self.send_button: PrimaryPushButton = PrimaryPushButton('发送', self)
        apply_primary_skin(self.send_button)
        actions.addWidget(self.stop_button)
        actions.addWidget(self.send_button)
        layout.addLayout(actions)
        self.settings_button.clicked.connect(lambda: self.settings_panel.setVisible(self.settings_panel.isHidden()))
        self.new_button.clicked.connect(controller.new_conversation)
        self.delete_button.clicked.connect(self._delete_conversation)
        self.conversation_combo.currentIndexChanged.connect(self._select_conversation)
        self.save_button.clicked.connect(self._save_settings)
        self.delete_key_button.clicked.connect(self._delete_key)
        self.send_button.clicked.connect(self._send)
        self.stop_button.clicked.connect(controller.cancel)
        self.approve_button.clicked.connect(lambda: self._approve(True))
        self.reject_button.clicked.connect(lambda: self._approve(False))
        self.open_source_button.clicked.connect(self._open_source)
        controller.changed.connect(self.refresh)
        controller.delta.connect(self._delta)
        controller.stream_reset.connect(self._reset_stream)
        controller.activity.connect(self.activity_label.setText)
        controller.error.connect(self.activity_label.setText)
        controller.busy_changed.connect(self._busy)
        controller.approval_requested.connect(lambda _: self._approval())
        controller.question_requested.connect(lambda _: self._question())
        controller.sources_changed.connect(self._sources)
        qconfig.themeChangedFinished.connect(self._apply_theme)
        self._apply_theme()
        self.refresh()

    def _apply_theme(self) -> None:
        """普通文本框沿用角色皮肤的深浅配色。"""
        palette = skin_palette()
        self.setStyleSheet("#chat_interface { background: transparent; }")
        for editor in (self.transcript, self.approval_details):
            editor.setStyleSheet(
                f"QPlainTextEdit {{ background: {palette.panel_top}; color: {palette.text}; "
                f"border: 1px solid {palette.edge}; border-radius: 8px; padding: 10px; }}")
        self.question_card.apply_theme()

    def on_interface_shown(self) -> None:
        self.controller.reload()

    def _fill_prompt(self, text: str) -> None:
        """提示只填入输入框，由用户决定是否发送。"""
        self.input.setPlainText(text)
        self.input.setFocus()

    def _send(self) -> None:
        text = self.input.toPlainText().strip()
        if text and not self.controller.busy and self.controller.send(text):
            self.input.clear()

    def _save_settings(self) -> None:
        key = self.key_input.text().strip() or None
        if self.controller.save_settings(self.model_combo.currentData(), self.intensity_combo.currentData(), key,
                                         web_search=self.web_search_switch.isChecked()):
            self.key_input.clear()
            self.refresh()

    def _delete_key(self) -> None:
        if MessageBox('删除密钥', '删除本机保存的 DeepSeek 密钥？', self.window()).exec():
            self.controller.delete_key()
            self.key_input.clear()
            self.refresh()

    def _delete_conversation(self) -> None:
        if MessageBox('删除对话', '将永久删除当前对话的本地记录，是否继续？', self.window()).exec():
            self.controller.delete_conversation()

    def _select_conversation(self, index: int) -> None:
        value = self.conversation_combo.itemData(index)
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
        self.approval_card.setVisible(bool(pending))
        if pending:
            self.approval_title.setText(pending['title'])
            self.approval_details.setPlainText(pending['details'])
            self.approve_button.setEnabled(True)
            self.reject_button.setEnabled(True)
        self._composer_visibility()

    def _busy(self, busy: bool) -> None:
        for widget in (self.conversation_combo, self.new_button, self.delete_button,
                       self.settings_panel, self.settings_button, self.send_button):
            widget.setEnabled(not busy)
        if busy:
            self.settings_panel.hide()
        self.delete_button.setEnabled(not busy and bool(self.controller.conversations))
        self.stop_button.setEnabled(busy)

    def _answer_question(self, request_id: str, choice_id: str | None, text: str) -> None:
        if not self.controller.answer_question(request_id, choice_id, text):
            self._question()

    def _question(self) -> None:
        self.question_card.set_question(self.controller.pending_question)
        self._composer_visibility()

    def _composer_visibility(self) -> None:
        """等待交互时由卡片承载输入，保留主输入草稿并让小窗口留出空间。"""
        self.input.setVisible(self.controller.pending_question is None and self.controller.pending_approval is None)

    def _sources(self) -> None:
        """仅显示实际工具来源；任意模型正文仍为不可执行的纯文本。"""
        current = self.source_combo.currentData()
        self.source_combo.clear()
        for source in self.controller.sources:
            if public_url(source.get('url')):
                self.source_combo.addItem(f"[{source['id']}] {source['title']}", userData=source['url'])
        count = self.source_combo.count()
        self.source_label.setText(f'检索来源 · {count}')
        self.sources_card.setVisible(count > 0)
        self.open_source_button.setEnabled(count > 0)
        index = self.source_combo.findData(current)
        self.source_combo.setCurrentIndex(index if index >= 0 else 0)

    def _open_source(self) -> None:
        url = self.source_combo.currentData()
        if public_url(url) and not QDesktopServices.openUrl(QUrl(url)):
            self.activity_label.setText('无法打开浏览器，可从对话记录复制来源地址。')

    def _render_messages(self) -> None:
        texts = []
        for message in self.controller.messages:
            role = {'user': '你', 'assistant': '蕾米埃尔', 'system': '提示'}.get(message.get('role'), '提示')
            state = {'error': ' · 未完成', 'cancelled': ' · 已取消'}.get(message.get('state'), '')
            texts.append(f"{role}{state}\n{message.get('content', '')}")
            for source in message.get('sources', []):
                texts.append(f"来源 [{source['id']}] {source['title']}\n{source['url']}")
        if self._stream:
            texts.append('蕾米埃尔\n' + self._stream)
        self.transcript.setPlainText('\n\n'.join(texts))
        self.history_stack.setCurrentWidget(self.transcript if texts else self.welcome)
        bar = self.transcript.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _delta(self, text: str) -> None:
        first = not self._stream
        self._stream += text
        if first:
            self._render_messages()
        else:
            # 只追加新正文，避免每个分片都重绘整段历史。
            self.transcript.moveCursor(QTextCursor.MoveOperation.End)
            self.transcript.insertPlainText(text)
            self.transcript.ensureCursorVisible()

    def _reset_stream(self) -> None:
        self._stream = ''
        self._render_messages()

    def refresh(self) -> None:
        self._stream = self.controller.streaming_text
        self.conversation_combo.blockSignals(True)
        self.conversation_combo.clear()
        for conversation in self.controller.conversations:
            self.conversation_combo.addItem(conversation['title'], userData=conversation['id'])
        if not self.controller.conversations:
            self.conversation_combo.addItem('新的对话', userData='')
        self.conversation_combo.setCurrentIndex(self.conversation_combo.findData(self.controller.current_conversation_id))
        self.conversation_combo.blockSignals(False)
        settings = self.controller.settings
        self.model_combo.setCurrentIndex(self.model_combo.findData(settings['model']))
        self.intensity_combo.setCurrentIndex(self.intensity_combo.findData(settings['intensity']))
        self.web_search_switch.setChecked(settings['web_search'])
        self.key_status.setText('密钥已保存在本机' if settings['has_key'] else '尚未保存密钥')
        self.key_input.clear()
        self.activity_label.setText(self.controller.status_text)
        self._render_messages()
        self._approval()
        self._question()
        self._sources()
        self._busy(self.controller.busy)
