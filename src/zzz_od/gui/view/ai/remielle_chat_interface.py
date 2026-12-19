"""主窗口与桌宠共用的对话页；消息、工具和用户决定在同一对话流中呈现。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QDesktopServices, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    MessageBox,
    PasswordLineEdit,
    PrimaryPushButton,
    PushButton,
    SwitchButton,
    TitleLabel,
    TransparentPushButton,
    TransparentToolButton,
    qconfig,
)

from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.ai.web_tools import public_url
from zzz_od.gui.widgets.chat_combo_box import ChatComboBox
from zzz_od.gui.widgets.chat_glass_bar import ChatGlassBar
from zzz_od.gui.widgets.chat_history import ChatHistory
from zzz_od.gui.widgets.chat_markdown import ChatMarkdown
from zzz_od.gui.widgets.chat_memory_dialog import ChatMemoryDialog
from zzz_od.gui.widgets.chat_message import (
    ChatActionButton,
    ChatAvatar,
    ChatComposer,
    ChatTranscript,
)
from zzz_od.gui.widgets.chat_prompt_card import ChatPromptDeck
from zzz_od.gui.widgets.chat_question_card import ChatQuestionCard
from zzz_od.gui.widgets.chat_settings_dialog import (
    ChatApiConnectionDialog,
    ChatSettingsDialog,
)
from zzz_od.gui.widgets.chat_task_plan import ChatTaskPlan
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_theme import (
    RemielleIconBadge,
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
        self._compact_history_open: bool = False
        self._wide_history_open: bool = True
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
        header.setSpacing(8)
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
        self.model_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        heading.addWidget(self.model_status)
        header.addLayout(heading, 1)
        self.receipt_button = TransparentPushButton(FluentIcon.HISTORY, '最近任务', self.main)
        self.receipt_button.setToolTip('定位到本次对话最近的任务并展开明细')
        self.receipt_button.setAccessibleName('查看最近任务明细')
        header.addWidget(self.receipt_button)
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
        self.api_button: TransparentToolButton = TransparentToolButton(FluentIcon.LINK, self)
        self.api_button.setFixedSize(32, 32)
        self.api_button.setToolTip('API 连接')
        self.api_button.setAccessibleName('API 连接')
        self.api_button.clicked.connect(self._show_api)
        self.permissions_button = TransparentToolButton(FluentIcon.FOLDER, self)
        self.permissions_button.setFixedSize(32, 32)
        self.permissions_button.setToolTip('查看或撤销电脑权限')
        self.permissions_button.setAccessibleName('电脑权限')
        self.permissions_button.setVisible(hasattr(controller, 'desktop_access'))
        self.permissions_button.clicked.connect(self._show_permissions)
        header.addWidget(self.permissions_button)
        header.addWidget(self.api_button)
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
        self.receipt_button.clicked.connect(self.transcript.reveal_receipt)
        self.transcript.open_requested.connect(self._open_source)
        if hasattr(controller, 'request_task_action'):
            self.transcript.task_action_requested.connect(controller.request_task_action)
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
        self.composer = ChatGlassBar(self)
        self.composer.setObjectName('chatComposer')
        compose = QVBoxLayout(self.composer)
        compose.setContentsMargins(14, 8, 10, 10)
        compose.setSpacing(4)
        self.input: ChatComposer = ChatComposer(self.composer)
        self.input.setPlaceholderText('给蕾米埃尔发消息')
        compose.addWidget(self.input)
        actions = self.composer_actions = QHBoxLayout()
        self.input_hint: CaptionLabel = CaptionLabel('等待你的选择', self.composer)
        actions.addWidget(self.input_hint)
        self.model_combo: ChatComboBox = ChatComboBox(self.composer)
        self.model_combo.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.model_combo.setAccessibleName('DeepSeek 模型')
        self.model_combo.setFixedWidth(104)
        self.intensity_combo: ChatComboBox = ChatComboBox(self.composer)
        self.intensity_combo.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.intensity_combo.setAccessibleName('结使化程度')
        self.intensity_combo.setFixedWidth(130)
        for title, value in self.MODELS:
            self.model_combo.addItem(title, userData=value)
        for title, value in self.INTENSITIES:
            self.intensity_combo.addItem(title.split(' · ')[0], userData=value)
        self.intensity_combo.setToolTip('结使化程度：从容应答、微光共鸣、羽翼展开、结使化')
        self.web_search_switch: SwitchButton = SwitchButton(self.composer)
        self.web_search_switch.setOnText('联网开启')
        self.web_search_switch.setOffText('联网关闭')
        self.web_search_switch.setAccessibleName('联网搜索')
        self.web_search_switch.setToolTip('直接切换联网搜索；搜索与网页读取按 DeepSeek 规则计费。')
        for control in (self.model_combo, self.intensity_combo, self.web_search_switch):
            actions.addWidget(control)
        actions.addStretch(1)
        self.stop_button: ChatActionButton = ChatActionButton(self.composer, stop=True)
        self.send_button: ChatActionButton = ChatActionButton(self.composer)
        actions.addWidget(self.stop_button)
        actions.addWidget(self.send_button)
        compose.addLayout(actions)
        column_layout.addWidget(self.composer)
        self.input.setToolTip('Enter 发送 · Shift+Enter 换行')
        self.send_button.setToolTip('发送消息（Enter）')
        self.setup_button: PushButton = PushButton('连接 DeepSeek，开始对话', self.welcome)
        self.setup_button.clicked.connect(self._show_api)
        welcome.insertWidget(welcome.count() - 1, self.setup_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.settings_button.clicked.connect(self._show_settings)
        self.new_button.clicked.connect(self._new_conversation)
        self.delete_button.clicked.connect(self._delete_conversation)
        self.history_panel.selected.connect(self._select_conversation)
        self.history_panel.new_requested.connect(self._new_conversation)
        self.history_panel.back_requested.connect(self._return_to_chat)
        self.save_button.clicked.connect(self._save_settings)
        self.save_key_button.clicked.connect(self._save_key)
        self.delete_key_button.clicked.connect(self._delete_key)
        self.model_combo.currentIndexChanged.connect(self._save_quick_settings)
        self.intensity_combo.currentIndexChanged.connect(self._save_quick_settings)
        self.web_search_switch.checkedChanged.connect(self._save_quick_settings)
        self.send_button.clicked.connect(self._send)
        self.input.submitted.connect(self._send)
        self.input.textChanged.connect(self._update_send)
        self.stop_button.clicked.connect(controller.cancel)
        self._visible_approval: tuple[str, int] | None = None
        self._pressed_approval: tuple[str, int] | None = None
        self.approve_button.pressed.connect(self._begin_approval)
        self.reject_button.pressed.connect(self._begin_approval)
        self.approve_button.clicked.connect(lambda: self._approve(True))
        self.reject_button.clicked.connect(lambda: self._approve(False))
        controller.changed.connect(self.refresh)
        controller.delta.connect(self._delta)
        controller.stream_reset.connect(self._reset_stream)
        controller.activity.connect(self._activity)
        controller.error.connect(self._show_error)
        controller.busy_changed.connect(self._busy)
        controller.approval_requested.connect(self._approval)
        controller.question_requested.connect(self._question)
        controller.sources_changed.connect(self._sources)
        controller.tool_steps_changed.connect(self._tools)
        if hasattr(controller, 'receipt_changed'):
            controller.receipt_changed.connect(self.transcript.update_receipt)
        controller.diagrams_changed.connect(self._tools)
        if hasattr(controller, 'ui_changed'):
            controller.ui_changed.connect(self._ui_changed)
            self.transcript.ui_state_changed.connect(controller.update_ui_state)
            self.transcript.form_submitted.connect(self._submit_ui_form)
        if hasattr(controller, 'account_data_removed'):
            controller.account_data_removed.connect(self._removed_account)
        qconfig.themeChangedFinished.connect(self._apply_theme)
        apply_control_skin(self)
        self._apply_theme()
        self.refresh()
        self._sync_sidebar()

    def _toggle_sidebar(self) -> None:
        """分别保留窄窗历史页和宽窗侧栏的显示选择。"""
        if self.width() < 920:
            self._compact_history_open = not self._compact_history_open
        else:
            self._wide_history_open = not self._wide_history_open
        self._sync_sidebar()

    def _sync_sidebar(self) -> None:
        """窄窗在历史和正文之间切换，宽窗保持并排布局。"""
        compact = self.width() < 920
        visible = self._compact_history_open if compact else self._wide_history_open
        self.history_panel.set_compact(compact)
        self.history_panel.setVisible(visible)
        self.new_button.setVisible(not visible)
        self.main.setVisible(not (compact and visible))
        self.main.layout().setContentsMargins(0 if compact else 16, 0, 0, 0)

    def _return_to_chat(self) -> None:
        """离开窄窗历史页，不覆盖宽窗侧栏的显示选择。"""
        if self.width() < 920:
            self._compact_history_open = False
            self._sync_sidebar()
            if self.input.isVisible():
                self.input.setFocus()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if hasattr(self, 'composer'):
            self._sync_sidebar()

    def _build_settings(self) -> None:
        self.settings_panel: ChatSettingsDialog = ChatSettingsDialog(self)
        self.auto_approve_switch: SwitchButton = self.settings_panel.auto_approve_switch
        self.save_button: PrimaryPushButton = self.settings_panel.save_button
        self.settings_panel.api_button.clicked.connect(self._settings_to_api)
        self.memory_panel: ChatMemoryDialog | None = ChatMemoryDialog(self.controller, self) if hasattr(self.controller, 'memory_snapshot') else None
        self.settings_panel.memory_button.setEnabled(self.memory_panel is not None)
        self.settings_panel.memory_button.clicked.connect(self._show_memory)
        self.settings_panel.permissions_button.setVisible(hasattr(self.controller, 'desktop_access'))
        self.settings_panel.permissions_button.clicked.connect(self._show_permissions)
        self.api_panel: ChatApiConnectionDialog = ChatApiConnectionDialog(self)
        self.key_input: PasswordLineEdit = self.api_panel.key_input
        self.key_status: CaptionLabel = self.api_panel.key_status
        self.delete_key_button: PushButton = self.api_panel.delete_key_button
        self.save_key_button: PrimaryPushButton = self.api_panel.save_button
        self.settings_panel.hide()
        self.api_panel.hide()

    def _build_approval(self) -> None:
        self.approval_card: RemielleCard = RemielleCard(self.transcript.tail, tone='gold')
        approval = QVBoxLayout(self.approval_card)
        approval.setContentsMargins(16, 12, 16, 12)
        approval.setSpacing(8)
        heading = QHBoxLayout()
        self.approval_icon = RemielleIconBadge(FluentIcon.INFO, self.approval_card, 'gold')
        heading.addWidget(self.approval_icon)
        self.approval_title: BodyLabel = BodyLabel(self.approval_card)
        self.approval_title.setTextFormat(Qt.TextFormat.PlainText)
        self.approval_title.setWordWrap(True)
        font = self.approval_title.font()
        font.setBold(True)
        self.approval_title.setFont(font)
        heading.addWidget(self.approval_title, 1)
        approval.addLayout(heading)
        self.approval_details = ChatMarkdown(self.approval_card)
        self.approval_details.setAccessibleName('操作详情')
        font = self.approval_details.font()
        font.setPointSizeF(11.5)
        self.approval_details.setFont(font)
        approval.addWidget(self.approval_details)
        self.plan_editor = ChatTaskPlan(self.approval_card)
        if hasattr(self.controller, 'edit_task_plan'):
            self.plan_editor.edited.connect(self.controller.edit_task_plan)
        self.plan_editor.hide()
        approval.addWidget(self.plan_editor)
        buttons = self.approval_actions = QHBoxLayout()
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
        self.composer.refresh_material()
        if self.controller.pending_approval:
            self._approval()
        self.send_button.update()
        self.stop_button.update()
        self.history_panel.apply_theme()
        self.settings_panel.apply_theme()
        self.api_panel.apply_theme()
        self.approval_details.setStyleSheet(
            f'QTextBrowser {{ background: transparent; color: {palette.text}; border: none; padding: 0; }}')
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
        planning = bool((self.controller.pending_approval or {}).get('plan'))
        self.activity_label.setVisible(bool(text) and ((self.controller.busy and not planning) or error))

    def _show_error(self, text: str) -> None:
        self._activity(text, is_error=True)
        if self.settings_panel.isVisible():
            self.settings_panel.status.setText(text)
            self.settings_panel.status.show()
        if self.api_panel.isVisible():
            self.api_panel.show_error(text)

    def _show_settings(self) -> None:
        self.settings_panel.sync_auto_approve(self.controller.settings['auto_approve'], reset=True)
        self.settings_panel.status.hide()
        self.settings_panel.show()
        self.settings_panel.raise_()
        self.settings_panel.activateWindow()

    def _show_permissions(self) -> None:
        from zzz_od.gui.widgets.chat_permissions_dialog import ChatPermissionsDialog
        self.settings_panel.reject()
        panel = ChatPermissionsDialog(self.controller, self)
        panel.open()

    def _show_memory(self) -> None:
        if self.memory_panel is not None:
            self.settings_panel.reject()
            self.memory_panel.open_memory()

    def _removed_account(self, account: int) -> None:
        self._drafts = {key: value for key, value in self._drafts.items() if not key.startswith(f'{account}:')}
        if account == self._account:
            self.input.clear()

    def _settings_to_api(self) -> None:
        self.settings_panel.reject()
        self._show_api()

    def _show_api(self) -> None:
        self.key_input.clear()
        self.refresh()
        self.api_panel.show()
        self.api_panel.raise_()
        self.api_panel.activateWindow()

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
            self.transcript.scroll_to_latest()

    def _save_settings(self) -> None:
        settings = self.controller.settings
        if self.controller.save_settings(settings['model'], settings['intensity'],
                                         auto_approve=self.auto_approve_switch.isChecked()):
            self.settings_panel.accept()
            self.refresh()

    def _save_key(self) -> None:
        if self.controller.save_key(self.key_input.text().strip()):
            self.api_panel.accept()
            self.refresh()

    def _save_quick_settings(self) -> None:
        self.controller.save_settings(self.model_combo.currentData(), self.intensity_combo.currentData(),
                                      web_search=self.web_search_switch.isChecked())
        self.refresh()

    def _delete_key(self) -> None:
        parent = self.api_panel if self.api_panel.isVisible() else self.window()
        if MessageBox('删除密钥', '删除本机保存的 DeepSeek 密钥？', parent).exec() and self.controller.delete_key():
            self.key_input.clear()
            self.refresh()

    def _delete_conversation(self) -> None:
        if MessageBox('删除对话', '将永久删除当前对话的本地记录。已保存的长期记忆可在「对话设置 → 长期记忆」另行整理，是否继续？', self.window()).exec():
            self.controller.delete_conversation()

    def _select_conversation(self, value: str) -> None:
        if value and not self.controller.busy:
            if value != self.controller.current_conversation_id:
                self.controller.select_conversation(value)
            self._return_to_chat()

    def _new_conversation(self) -> None:
        if not self.controller.busy:
            self.controller.new_conversation()
            self._return_to_chat()

    def _begin_approval(self) -> None:
        """主窗口与桌宠可同时编辑，按下时只确认屏幕上这一版。"""
        self._pressed_approval = self._visible_approval

    def _approve(self, accepted: bool) -> None:
        pressed, self._pressed_approval = self._pressed_approval, None
        if pressed is None or pressed != self._visible_approval:
            return
        self.approve_button.setEnabled(False)
        self.reject_button.setEnabled(False)
        self.controller.approve(pressed[0], accepted)

    @Slot()
    def _approval(self) -> None:
        pending = self.controller.pending_approval
        changed = self.approval_card.isHidden() and bool(pending)
        self.approval_card.setVisible(bool(pending))
        plan = pending.get('plan') if pending else None
        self._visible_approval = (pending['id'], plan['revision'] if plan else 0) if pending else None
        self.plan_editor.setVisible(bool(plan))
        if plan:
            self.activity_label.hide()
        self.approval_details.setVisible(not plan)
        self.approval_icon.setVisible(not plan)
        # 清单可能超过一屏，确认与取消始终留在底部操作栏。
        if bool(plan) != (self.approve_button.parentWidget() is self.composer):
            actions = self.composer_actions if plan else self.approval_actions
            for button in (self.reject_button, self.approve_button):
                actions.addWidget(button)
                button.show()
        if pending:
            if plan:
                self.approval_title.setText(f"本次任务  ·  {plan['account_name']}")
                self.plan_editor.sync(pending['id'], plan, pending.get('warning', ''))
            else:
                self.approval_title.setText(pending['title'])
                if self.approval_details.toPlainText() != pending['details']:
                    self.approval_details.setPlainText(pending['details'])
            self.reject_button.setText('取消' if plan else '这次不执行')
            self.approve_button.setText(pending.get('confirm_text', '确认执行'))
            self.approve_button.setEnabled(not plan or plan['can_start'])
            self.reject_button.setEnabled(True)
        self._composer_visibility()
        if changed:
            self._return_to_chat()
            self.history_stack.setCurrentWidget(self.transcript)
            self.transcript.reveal_interaction()

    def _busy(self, busy: bool) -> None:
        self.history_panel.set_busy(busy)
        self.transcript.set_task_actions_enabled(not busy)
        for widget in (self.new_button, self.settings_panel, self.settings_button,
                       self.api_panel, self.api_button, self.model_combo, self.intensity_combo, self.web_search_switch):
            widget.setEnabled(not busy)
        if busy:
            self.settings_panel.reject()
            self.api_panel.reject()
        self.delete_button.setEnabled(not busy and bool(self.controller.conversations))
        self.stop_button.setEnabled(busy)
        self.stop_button.setVisible(busy)
        self._composer_visibility()

    def _answer_question(self, request_id: str, choice_id: str | None, text: str) -> None:
        if not self.controller.answer_question(request_id, choice_id, text):
            self.question_card.retry_submission(request_id)

    @Slot()
    def _question(self) -> None:
        pending = self.controller.pending_question
        changed = self.question_card.isHidden() and bool(pending)
        self.question_card.set_question(pending)
        self._composer_visibility()
        if changed:
            self._return_to_chat()
            self.history_stack.setCurrentWidget(self.transcript)
            self.transcript.reveal_interaction()

    def _composer_visibility(self) -> None:
        pending = (self.controller.pending_question is not None or self.controller.pending_approval is not None
                   or getattr(self.controller, 'pending_ui_form', None) is not None)
        for control in (self.input, self.model_combo, self.intensity_combo, self.web_search_switch):
            control.setVisible(not pending)
        self.send_button.setVisible(not pending and not self.controller.busy)
        plan = (self.controller.pending_approval or {}).get('plan')
        self.stop_button.setVisible(self.controller.busy and not plan)
        self.composer.setVisible(not pending or self.controller.busy or bool(plan))
        self.input_hint.setText(plan['source'] if plan else '等待你的选择')
        self.input_hint.setVisible(pending)
        self._sync_receipt_button()
        self._update_send()

    def _update_send(self) -> None:
        pending = (self.controller.pending_question is not None or self.controller.pending_approval is not None
                   or getattr(self.controller, 'pending_ui_form', None) is not None)
        self.send_button.setEnabled(not self.controller.busy and not pending and bool(self.input.toPlainText().strip()))

    def _sources(self) -> None:
        self._render_messages()

    def _tools(self) -> None:
        self._render_messages()
        self._sync_receipt_button()

    def _sync_receipt_button(self) -> None:
        self.receipt_button.setVisible(not self.input.isHidden() and self.transcript.latest_receipt_index() is not None)

    def _ui_changed(self) -> None:
        pending = getattr(self.controller, 'pending_ui_form', None)
        request_id = pending['id'] if pending else ''
        new_form = bool(request_id and request_id != getattr(self, '_ui_form_id', ''))
        self._ui_form_id: str = request_id
        self._render_messages()
        self._composer_visibility()
        if new_form:
            self._return_to_chat()
            self.history_stack.setCurrentWidget(self.transcript)
            self.transcript.reveal_interaction()

    def _submit_ui_form(self, request_id: str, values: dict[str, Any], cancelled: bool) -> None:
        if not self.controller.submit_ui_form(request_id, values, cancelled=cancelled):
            self._render_messages()

    def _open_source(self, url: str) -> None:
        if public_url(url) and not QDesktopServices.openUrl(QUrl(url)):
            self._show_error('无法打开浏览器，可从来源按钮的提示中复制地址。')

    def _render_messages(self) -> None:
        live = {'tool_steps': self.controller.tool_steps, 'sources': self.controller.sources,
                'diagrams': self.controller.diagrams,
                **({'ui': self.controller.ui_document} if getattr(self.controller, 'ui_document', None) else {}),
                'active_form': getattr(self.controller, 'pending_ui_form', None)} if self.controller.busy else None
        if (live and not self._stream and not any(live.values())
                and (self.controller.pending_question or self.controller.pending_approval)):
            live = None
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
                self.settings_panel.reject()
                self.api_panel.reject()
                self._return_to_chat()
            self.input.setPlainText(self._drafts.get(key, ''))
            self._account, self._conversation_key = account, key
        self._stream = self.controller.streaming_text
        self._stream_timer.stop()
        self.history_panel.set_conversations(self.controller.conversations, self.controller.current_conversation_id)
        settings = self.controller.settings
        with QSignalBlocker(self.model_combo), QSignalBlocker(self.intensity_combo), QSignalBlocker(self.web_search_switch):
            self.model_combo.setCurrentIndex(self.model_combo.findData(settings['model']))
            self.intensity_combo.setCurrentIndex(self.intensity_combo.findData(settings['intensity']))
            self.web_search_switch.setChecked(settings['web_search'])
        self.settings_panel.sync_auto_approve(settings['auto_approve'])
        self.api_panel.sync_saved_key(settings['has_key'])
        self.setup_button.setVisible(not settings['has_key'])
        model = {value: title for title, value in self.MODELS}[settings['model']]
        intensity = next(title.split(' · ')[0] for title, value in self.INTENSITIES if value == settings['intensity'])
        self.model_status.setText('DeepSeek  ·  ' + ('自动同意已开启' if settings['auto_approve'] else '操作前向你确认'))
        self.model_status.setToolTip(f'{model} · {intensity} · 结使化程度可在输入栏切换')
        self._activity(self.controller.status_text)
        self._render_messages()
        self._approval()
        self._question()
        self._busy(self.controller.busy)
