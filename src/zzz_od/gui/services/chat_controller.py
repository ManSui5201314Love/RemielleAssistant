"""原生对话宿主：模型在线程中运行，账号和业务工具只在 Qt 主线程处理。"""
from __future__ import annotations

import time
from concurrent.futures import Future, TimeoutError
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from threading import Event, Thread
from typing import TYPE_CHECKING, Any, Literal
from uuid import uuid4

from PySide6.QtCore import QCoreApplication, QObject, Qt, QThread, QTimer, Signal, Slot

from one_dragon.utils.log_utils import log
from one_dragon.utils.os_utils import get_work_dir
from zzz_od.ai.agent import Agent
from zzz_od.ai.desktop_access import DesktopAccess, Grant
from zzz_od.ai.desktop_tools import DESKTOP_NAMES, DesktopTools, prompt_for
from zzz_od.ai.desktop_tools import definitions as desktop_definitions
from zzz_od.ai.diagram_tools import DIAGRAM_TOOL_DEFINITION, parse_diagram
from zzz_od.ai.game_tools import (
    READ_TOOL_NAMES,
    TOOL_DEFINITIONS,
    GameTools,
    ToolRequest,
)
from zzz_od.ai.generative_ui.datasets import DataCatalog
from zzz_od.ai.generative_ui.state import validate_form_values
from zzz_od.ai.generative_ui.tools import UI_TOOL_DEFINITION, UIStateManager
from zzz_od.ai.interaction_tools import QUESTION_TOOL_DEFINITION, Question
from zzz_od.ai.memory import MemoryStore, memory_context
from zzz_od.ai.memory_tools import (
    MEMORY_TOOL_DEFINITIONS,
    MEMORY_TOOL_NAMES,
    MemoryTools,
)
from zzz_od.ai.persona import system_prompt
from zzz_od.ai.provider import Cancelled, DeepSeekProvider, ProviderError
from zzz_od.ai.storage import ChatSettings, ConversationStore, SecretStore
from zzz_od.ai.task_plan import remember_daily, simple_daily
from zzz_od.ai.task_receipt import make_receipt, receipt_text, valid_receipt
from zzz_od.ai.tool_activity import TOOL_TITLES, result_summary, validate_steps
from zzz_od.ai.web_tools import (
    WEB_TOOL_DEFINITIONS,
    WEB_TOOL_NAMES,
    WebTools,
    validate_sources,
)
from zzz_od.gui.services.chat_task_actions import (
    TASK_ACTIONS,
    ChatTaskActions,
    TaskTargets,
    conversation_receipt,
)
from zzz_od.gui.services.chat_task_plan import ChatTaskPlanner, PlanInputError
from zzz_od.gui.services.chat_task_tracker import ChatTaskTracker
from zzz_od.gui.services.miyoushe_controller import MiyousheController
from zzz_od.miyoushe.record_models import dashboard_for_model
from zzz_od.miyoushe.service import (
    MIYOUSHE_TOOL_DEFINITIONS,
    MIYOUSHE_TOOL_NAMES,
    MiyousheService,
)
from zzz_od.miyoushe.store import MiyousheStore

if TYPE_CHECKING:
    from collections.abc import Callable

    from zzz_od.context.zzz_context import ZContext
    from zzz_od.gui.services.schedule_controller import ScheduleController


@dataclass(slots=True)
class Turn:
    """一次生成的身份，迟到的信号不能混入其他账号或会话。"""

    id: str
    account: int
    conversation_id: str
    user_index: int
    auto_approve: bool = False
    desktop: tuple[Grant, ...] = ()
    cancel: Event = field(default_factory=Event)
    partial: str = ''
    sources: list[dict[str, Any]] = field(default_factory=list)
    save_warning: str = ''
    tool_steps: list[dict[str, str]] = field(default_factory=list)
    diagrams: list[dict[str, Any]] = field(default_factory=list)
    ui: UIStateManager = field(default_factory=lambda: UIStateManager(uuid4().hex))
    datasets: DataCatalog = field(default_factory=DataCatalog)
    visible_size: int = 0
    limit_message: str = ''
    memory_tools: MemoryTools | None = None
    task_targets: TaskTargets = field(default_factory=dict)
    retry_requested: bool = False
    local_action: bool = False
    user_text: str = ''
    plan_state: Literal['new', 'correctable', 'closed'] = 'new'


@dataclass(frozen=True, slots=True)
class UIFormQuestion:
    """生成表单复用普通提问的等待身份与超时，不生成第二条 Agent。"""

    component: dict[str, Any]

    @property
    def question(self) -> str:
        return self.component['title']


@dataclass(slots=True)
class Invocation:
    """工作线程向 Qt 主线程请求一个已注册工具。"""

    turn: Turn
    name: str
    arguments: dict[str, Any]
    result: Future[dict[str, Any]] = field(default_factory=Future)
    preview: ToolRequest | None = None


class ChatController(QObject):
    """会话、设置、取消和具体操作确认的唯一界面入口。"""

    changed = Signal()
    delta = Signal(str)
    stream_reset = Signal()
    activity = Signal(str)
    approval_requested = Signal(object)
    question_requested = Signal(object)
    sources_changed = Signal()
    tool_steps_changed = Signal()
    receipt_changed = Signal(object)
    diagrams_changed = Signal()
    ui_changed = Signal()
    memory_changed = Signal()
    account_data_removed = Signal(int)
    busy_changed = Signal(bool)
    error = Signal(str)
    _stream = Signal(object, str)
    _round_started = Signal(object)
    _progress = Signal(object, str)
    _finished = Signal(object, str, str, str, object)
    _tool = Signal(object)
    _web_sources = Signal(object, object)
    _tool_progress = Signal(object, object)
    _miyoushe_changed = Signal(int)

    def __init__(self, ctx: ZContext, schedules: ScheduleController,
                 parent: QObject | None = None, root: Path | None = None,
                 provider_factory: Callable[..., Any] | None = None,
                 web_factory: Callable[..., WebTools] | None = None) -> None:
        app = QCoreApplication.instance()
        if app is None or QThread.currentThread() != app.thread():
            raise RuntimeError('对话控制器必须在 Qt 主线程创建')
        super().__init__(parent)
        self.ctx: ZContext = ctx
        self.root: Path = root or Path(get_work_dir()) / 'config'
        self.desktop_access = DesktopAccess(self.root, Path(get_work_dir()))
        self.config: ChatSettings = ChatSettings(self.root / 'remielle_ai.yml')
        self.secrets: SecretStore = SecretStore(self.root / 'ai' / 'deepseek.bin')
        self.store: ConversationStore = ConversationStore(self.root / 'ai' / 'conversations')
        self.memory_store: MemoryStore = MemoryStore(self.root / 'ai' / 'memory')
        self.tools: GameTools = GameTools(ctx, schedules)
        self.task_actions = ChatTaskActions(self.tools)
        self.task_planner = ChatTaskPlanner(self.tools, self.memory_store)
        self.task_tracker: ChatTaskTracker = ChatTaskTracker(self.tools, self.store, self)
        self.task_tracker.updated.connect(self._receipt_updated)
        self.task_tracker.save_failed.connect(self._receipt_save_failed)
        self._provider_factory: Callable[..., Any] = provider_factory or DeepSeekProvider
        self._web_factory: Callable[..., WebTools] = web_factory or WebTools
        self._account: int = ctx.current_instance_idx
        self._miyoushe_service: MiyousheService = MiyousheService(MiyousheStore(self.root / 'miyoushe'))
        self.miyoushe: MiyousheController = MiyousheController(self._miyoushe_service, self._account, self)
        self._turn: Turn | None = None
        self._thread: Thread | None = None
        self._closed: Event = Event()
        self._pending: tuple[str, Invocation, ToolRequest | Question | UIFormQuestion, float] | None = None
        self.current_conversation_id: str = ''
        self.messages: list[dict[str, Any]] = []
        self.conversations: list[dict[str, Any]] = []
        self.status_text: str = self.config.load_error or '来，今天想聊些什么？'
        self.status_is_error: bool = bool(self.config.load_error)
        self._stream.connect(self._on_stream, Qt.ConnectionType.QueuedConnection)
        self._round_started.connect(self._on_round_started, Qt.ConnectionType.QueuedConnection)
        self._progress.connect(self._on_progress, Qt.ConnectionType.QueuedConnection)
        self._finished.connect(self._on_finished, Qt.ConnectionType.QueuedConnection)
        self._tool.connect(self._on_tool, Qt.ConnectionType.QueuedConnection)
        self._web_sources.connect(self._on_sources, Qt.ConnectionType.QueuedConnection)
        self._tool_progress.connect(self._on_tool_progress, Qt.ConnectionType.QueuedConnection)
        self._miyoushe_changed.connect(self._on_miyoushe_changed, Qt.ConnectionType.QueuedConnection)
        self._timer: QTimer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._expire_approval)
        self._timer.timeout.connect(self.task_tracker.poll)
        self._timer.start()
        self.reload()

    @property
    def busy(self) -> bool:
        """取消后等待工作线程退出，不能并发发起下一轮。"""
        return self._turn is not None

    @property
    def account_id(self) -> int:
        """界面用账号身份隔离草稿，不需要读取完整上下文。"""
        return self._account

    def memory_snapshot(self) -> dict[str, Any]:
        """只读取当前账号；损坏状态明确返回，不能用空值自动覆盖。"""
        try:
            return self.memory_store.snapshot(self._account)
        except (ValueError, OSError) as error:
            return {'account': self._account, 'revision': None, 'enabled': False, 'entries': [], 'error': str(error)}

    def _change_memory(self, account: int, action: Callable[[], object]) -> bool:
        if not self._idle() or account != self._account or account != self.ctx.current_instance_idx:
            return False
        try:
            action()
        except (ValueError, OSError) as error:
            self._fail(str(error) if isinstance(error, ValueError) else '记忆保存失败，请检查磁盘权限与空间')
            return False
        self.memory_changed.emit()
        return True

    def set_memory_enabled(self, account: int, revision: str, enabled: bool) -> bool:
        return self._change_memory(account, lambda: self.memory_store.set_enabled(account, enabled, expected_revision=revision))

    def edit_memory(self, account: int, revision: str, identity: str, topic: str, text: str,
                    expires_on: str | None = None) -> bool:
        return self._change_memory(account, lambda: self.memory_store.edit(account, identity, topic=topic, text=text,
                                   expected_revision=revision, expires_on=expires_on))

    def delete_memory(self, account: int, revision: str, identity: str) -> bool:
        return self._change_memory(account, lambda: self.memory_store.delete(account, [identity], expected_revision=revision))

    def clear_memories(self, account: int, revision: str | None) -> bool:
        return self._change_memory(account, lambda: self.memory_store.clear(account, expected_revision=revision))

    def remove_account_data(self, account: int) -> bool:
        """账号删除入口调用；先等待对话结束，防止旧回调重建已清理的会话。"""
        if not self._idle():
            return False
        try:
            try:
                revision = self.memory_store.snapshot(account)['revision']
            except ValueError:
                revision = None
            self.desktop_access.clear(account)
            self.memory_store.clear(account, expected_revision=revision, preserve_enabled=False)
            self.store.delete_account(account)
            self.task_tracker.discard(account)
        except (ValueError, OSError):
            self._fail('账号关联的 AI 数据未能全部清理，账号条目已保留；已清理的条目不会恢复，请检查目录权限后重试')
            return False
        if account == self._account:
            self.current_conversation_id, self.messages, self.conversations = '', [], []
        self.account_data_removed.emit(account)
        self.memory_changed.emit()
        self.changed.emit()
        return True

    @property
    def tool_steps(self) -> list[dict[str, str]]:
        """当前轮的有限过程快照；旧会话的过程随对应答案读取。"""
        turn = self._turn
        if turn is None or turn.account != self._account or turn.conversation_id != self.current_conversation_id:
            return []
        return [dict(step) for step in turn.tool_steps]

    @property
    def streaming_text(self) -> str:
        """页面重新打开时恢复当前轮的正文，不暴露内部推理。"""
        turn = self._turn
        return turn.partial if (turn is not None and turn.account == self._account
                                and turn.conversation_id == self.current_conversation_id) else ''

    @property
    def settings(self) -> dict[str, Any]:
        """只提供是否存在密钥，界面永远拿不到原值。"""
        return {'model': self.config.model, 'intensity': self.config.intensity,
                'web_search': self.config.web_search, 'auto_approve': self.config.auto_approve,
                'has_key': self.secrets.path.is_file()}

    @property
    def diagrams(self) -> list[dict[str, Any]]:
        """只返回当前轮讲解图；历史图示跟随其所属消息读取。"""
        return deepcopy(self._turn.diagrams) if self._turn is not None and self._active(self._turn) else []

    @property
    def sources(self) -> list[dict[str, Any]]:
        """只显示当前轮或最新一条回复的真实联网来源。"""
        turn = self._turn
        if turn is not None and turn.account == self._account and turn.conversation_id == self.current_conversation_id:
            return [dict(source) for source in turn.sources]
        message = next((item for item in reversed(self.messages) if item['role'] == 'assistant'), {})
        return [dict(source) for source in message.get('sources', [])]

    @property
    def pending_question(self) -> dict[str, Any] | None:
        """主窗口和桌宠恢复同一张提问卡，不创建第二个等待任务。"""
        pending = self._pending
        if pending is None or not isinstance(pending[2], Question):
            return None
        return {'id': pending[0], **pending[2].snapshot()}

    @property
    def ui_document(self) -> dict[str, Any] | None:
        """完整组件可以边流式边操作，尚未校验的工具分片不会进入界面。"""
        turn = self._turn
        if turn is None or not self._active(turn):
            return None
        document = turn.ui.document()
        return document if document['components'] else None

    @property
    def pending_ui_form(self) -> dict[str, str] | None:
        pending = self._pending
        if pending is None or not isinstance(pending[2], UIFormQuestion):
            return None
        return {'id': pending[0], 'response_id': pending[1].turn.ui.response_id,
                'component_id': pending[2].component['component_id']}

    @property
    def pending_approval(self) -> dict[str, Any] | None:
        if self._pending is None or not isinstance(self._pending[2], ToolRequest):
            return None
        request_id, _, request, _ = self._pending
        if request.name == 'draft_task_plan':
            return {'id': request_id, 'title': request.title, 'details': request.details,
                    **self.task_planner.preview(request)}
        confirm = '跳过缺项并运行' if request.start_check and request.start_check.skipped else '确认执行'
        if request.name == 'desktop_delete':
            confirm = '确认永久删除'
        elif request.name in DESKTOP_NAMES:
            confirm = '仅这一次'
        return {'id': request_id, 'title': request.title, 'details': request.details, 'confirm_text': confirm}

    def _fail(self, message: str) -> None:
        """仅记录预先清理过的界面消息，不输出 Provider 请求或原始异常。"""
        self.status_text = message
        self.status_is_error = True
        log.warning('对话：%s', message)
        self.error.emit(message)

    def _idle(self) -> bool:
        if self._closed.is_set():
            return False
        if self.busy:
            self._fail('请先停止本轮生成，再修改会话或设置')
            return False
        return True

    def reload(self) -> None:
        """刷新本地快照，不联网，不重置正在显示的流式内容。"""
        if self._closed.is_set():
            return
        if self.ctx.current_instance_idx != self._account:
            self.account_changed()
            return
        try:
            self.conversations = self.store.list(self._account)
            if not self.current_conversation_id and self.conversations:
                self.current_conversation_id = self.conversations[0]['id']
            if self.current_conversation_id:
                self.messages = self.store.load(self._account, self.current_conversation_id)['messages']
                self.task_tracker.restore(self._account, self.current_conversation_id, self.messages)
        except (ValueError, OSError) as error:
            self._fail(str(error))
            self.messages = []
        self.changed.emit()

    def account_changed(self) -> None:
        """停止旧账号对话和确认，已确认的游戏任务继续遵守既有生命周期。"""
        if self._closed.is_set():
            return
        self.cancel()
        self.desktop_access.end_session(self._account)
        self._account = self.ctx.current_instance_idx
        self.miyoushe.account_changed(self._account)
        self.status_text, self.status_is_error = '我在，接着说吧。', False
        self.current_conversation_id = ''
        self.messages = []
        self.conversations = []
        self.reload()
        self.memory_changed.emit()

    def new_conversation(self) -> None:
        if not self._idle():
            return
        try:
            self.current_conversation_id = self.store.create(self._account)['id']
            self.desktop_access.end_session(self._account)
        except (ValueError, OSError) as error:
            self._fail(str(error))
            return
        self.status_text, self.status_is_error = '我在，接着说吧。', False
        self.reload()

    def select_conversation(self, conversation_id: str) -> None:
        if not self._idle():
            return
        try:
            if conversation_id != self.current_conversation_id:
                self.desktop_access.end_session(self._account)
            messages = self.store.load(self._account, conversation_id)['messages']
        except (ValueError, OSError) as error:
            # 损坏的文件仍可选中并明确删除，但不能当作空会话覆盖。
            if any(item['id'] == conversation_id for item in self.conversations):
                self.current_conversation_id = conversation_id
                self.messages = []
                self.changed.emit()
            self._fail(str(error))
            return
        self.current_conversation_id = conversation_id
        self.messages = messages
        self.task_tracker.restore(self._account, conversation_id, messages)
        self.status_text, self.status_is_error = '我在，接着说吧。', False
        self.changed.emit()

    def delete_conversation(self) -> None:
        if not self._idle() or not self.current_conversation_id:
            return
        try:
            self.store.delete(self._account, self.current_conversation_id)
            self.desktop_access.end_session(self._account)
            self.task_tracker.discard(self._account, self.current_conversation_id)
        except (ValueError, OSError) as error:
            self._fail(str(error))
            return
        self.current_conversation_id = ''
        self.messages = []
        self.reload()

    def save_settings(self, model: str, intensity: str, key: str | None = None,
                      web_search: bool | None = None, auto_approve: bool | None = None) -> bool:
        if not self._idle():
            return False
        try:
            self.config.validate(model, intensity)
            if web_search is not None and type(web_search) is not bool:
                raise ValueError('联网搜索必须为开关值')
            if auto_approve is not None and type(auto_approve) is not bool:
                raise ValueError('自动同意必须为开关值')
            if self.config.load_error:
                raise ValueError(self.config.load_error)
            if key is not None:
                self.secrets.save(key)
            self.config.save(model, intensity, web_search=web_search, auto_approve=auto_approve)
        except (ValueError, OSError) as error:
            self._fail(str(error))
            return False
        self.status_text = '对话设置已保存。下一轮就按这个来。'
        self.status_is_error = False
        self.changed.emit()
        return True

    def save_key(self, key: str) -> bool:
        """API 连接只写加密凭证，不附带保存其他页面的设置。"""
        if not self._idle():
            return False
        try:
            self.secrets.save(key)
        except (ValueError, OSError) as error:
            self._fail(str(error))
            return False
        self.status_text = 'DeepSeek 密钥已加密保存在本机，发送消息时建立连接。'
        self.status_is_error = False
        self.changed.emit()
        return True

    def delete_key(self) -> bool:
        if not self._idle():
            return False
        try:
            self.secrets.delete()
        except OSError:
            self._fail('删除本地密钥失败，请检查目录权限')
            return False
        self.status_text = '本机密钥已删除，对话记录仍然保留。'
        self.status_is_error = False
        self.changed.emit()
        return True

    def send(self, text: str) -> bool:
        """先保存用户消息，再启动本轮；没有密钥时不创建虚假的请求状态。"""
        if not self._idle():
            return False
        if self.ctx.current_instance_idx != self._account:
            self.account_changed()
        if not isinstance(text, str) or not text.strip() or len(text) > 8000:
            self._fail('请输入 1 到 8000 字的消息')
            return False
        memory_tools: MemoryTools | None = None
        memory_warning = ''
        try:
            if self.config.load_error:
                raise ValueError(self.config.load_error)
            key = self.secrets.read()
            provider = self._provider_factory(key, self.config.model, self.config.intensity)
            web = self._web_factory(key) if self.config.web_search else None
            prompt = system_prompt() + (f'\n当前电脑时间：{datetime.now().astimezone().isoformat()}。'
                                        f'联网搜索：{"已开启" if web is not None else "已关闭，不能声称已联网核实"}。'
                                        f'工具授权：{"游戏工具已开启自动同意，清单、提问与电脑操作另行授权" if self.config.auto_approve else "逐次确认，等待应用返回授权结果"}。')
            if not self.current_conversation_id:
                self.current_conversation_id = self.store.create(self._account)['id']
            try:
                desktop = self.desktop_access.snapshot(self._account)
            except (ValueError, OSError):
                desktop = ()
                memory_warning = '电脑权限无法读取，本轮已停用。'
            prompt += prompt_for(desktop)
            self.task_tracker.poll()
            receipt = conversation_receipt(self.messages)
            if receipt:
                prompt += (f"\n本会话最近一次任务的 request_id 为 {receipt['request_id']}，"
                           f"回执状态为 {receipt['state']}。相关追问用 get_task_followup 核对，以最新工具结果为准。")
            user_index, history = self.store.begin(self._account, self.current_conversation_id, text.strip())
            try:
                memories = self.memory_store.start_turn(self._account)
                if memories['enabled']:
                    memory_tools = MemoryTools(self.memory_store, self._account, self.current_conversation_id,
                                               user_index, text.strip(), memories['revision'])
                    if remember_daily(memory_tools, text.strip()):
                        memories = self.memory_store.snapshot(self._account)
                        prompt += '\n本轮用户定义的日常安排已保存在当前账号，勿重复保存或直接执行。'
                        self.memory_changed.emit()
                prompt += memory_context(memories, self.memory_store.retrieve(self._account, text.strip()))
            except (ValueError, OSError):
                memory_warning = '长期记忆暂不可用，原文件已保留；本轮按当前对话继续。'
                prompt += '\n' + memory_warning + '不可声称已保存或检索长期记忆。'
            context: list[dict[str, Any]] = [{'role': 'system', 'content': prompt}, *history]
        except (ValueError, OSError, ProviderError) as error:
            self._fail(str(error))
            return False
        turn = Turn(uuid4().hex, self._account, self.current_conversation_id, user_index,
                    auto_approve=self.config.auto_approve, memory_tools=memory_tools, save_warning=memory_warning,
                    user_text=text.strip(), desktop=desktop)
        self._turn = turn
        self.status_text = '蕾米埃尔正在想一想…'
        self.status_is_error = False
        self.reload()
        self.busy_changed.emit(True)
        self._thread = Thread(target=self._run, args=(turn, provider, context, web), name='remielle-chat', daemon=True)
        self._thread.start()
        return True

    def _run(self, turn: Turn, provider: Any, context: list[dict[str, Any]], web: WebTools | None) -> None:
        """后台只访问本轮上下文，存储与 UI 状态统一回到主线程落地。"""
        content, state, message = '', 'complete', ''
        exchange: list[dict[str, Any]] = []
        try:
            definitions = [*TOOL_DEFINITIONS, *MIYOUSHE_TOOL_DEFINITIONS, QUESTION_TOOL_DEFINITION, DIAGRAM_TOOL_DEFINITION, UI_TOOL_DEFINITION,
                           *(MEMORY_TOOL_DEFINITIONS if turn.memory_tools is not None else []),
                           *desktop_definitions(turn.desktop), *(WEB_TOOL_DEFINITIONS if web is not None else [])]

            def execute(name: str, arguments: dict[str, Any], cancel: Event) -> dict[str, Any]:
                step = {'id': uuid4().hex, 'name': name, 'title': TOOL_TITLES[name],
                        'state': 'running' if name in READ_TOOL_NAMES or name in WEB_TOOL_NAMES or name in MIYOUSHE_TOOL_NAMES or name in MEMORY_TOOL_NAMES or name in {'show_diagram', 'render_ui'} else 'waiting',
                        'detail': ''}
                self._emit(self._tool_progress, turn, dict(step))
                try:
                    result = execute_tool(name, arguments, cancel)
                except Cancelled:
                    step.update(state='cancelled', detail='本次调用已取消')
                    self._emit(self._tool_progress, turn, dict(step))
                    raise
                except Exception:
                    step.update(state='failed', detail='调用异常，本轮对话已停止')
                    self._emit(self._tool_progress, turn, dict(step))
                    raise
                step['state'], step['detail'] = result_summary(result, name)
                self._emit(self._tool_progress, turn, dict(step))
                return result

            def execute_tool(name: str, arguments: dict[str, Any], cancel: Event) -> dict[str, Any]:
                if name in DESKTOP_NAMES:
                    desktop = DesktopTools(self.desktop_access, turn.account, turn.desktop)
                    return desktop.call(name, arguments, lambda: self._active(turn),
                                        lambda request: self._invoke(turn, name, {}, request).get('authorized') is True)
                if name == 'get_account_state' and arguments.get('section') == 'daily':
                    local = self._invoke(turn, name, arguments)
                    if not local.get('ok'):
                        return local
                    if not self._active(turn):
                        raise Cancelled()
                    self._emit(self._progress, turn, '正在合并今日账号安排与米游社便笺…')
                    notes = self._miyoushe_service.query(turn.account, 'get_miyoushe_notes', {}, cancel)
                    if not self._active(turn):
                        raise Cancelled()
                    self._emit(self._miyoushe_changed, turn.account)
                    result = self.tools.with_daily_notes(local, notes)
                    datasets = self._with_ui_datasets(turn, 'get_miyoushe_notes', notes).get('ui_datasets')
                    if datasets:
                        result['ui_datasets'] = datasets
                    return result
                if name in MIYOUSHE_TOOL_NAMES:
                    self._emit(self._progress, turn, {
                        'get_miyoushe_notes': '正在查询米游社便笺…',
                        'get_miyoushe_dashboard': '正在同步米游社游戏档案…',
                    }.get(name, '正在查看米游社绑定…'))
                    result = self._miyoushe_service.query(turn.account, name, arguments, cancel)
                    self._emit(self._miyoushe_changed, turn.account)
                    safe = dashboard_for_model(result) if name == 'get_miyoushe_dashboard' else result
                    return self._with_ui_datasets(turn, name, safe)
                if name in WEB_TOOL_NAMES:
                    if web is None:
                        return {'ok': False, 'error': '联网搜索已关闭，请由用户在聊天输入栏开启'}
                    self._emit(self._progress, turn, '正在搜索公开资料…' if name == 'web_search' else '正在读取网页正文…')
                    result = web.execute(name, arguments, cancel)
                    turn.datasets.record_web_sources(web.sources)
                    self._emit(self._web_sources, turn, web.sources)
                    return result
                return self._invoke(turn, name, arguments)

            agent = Agent(provider, execute, definitions)
            content = agent.run(context, turn.cancel,
                                lambda text: self._emit(self._stream, turn, text),
                                lambda text: self._emit(self._progress, turn, text),
                                lambda: self._emit(self._round_started, turn))
            if turn.cancel.is_set():
                raise Cancelled()
            # 电脑工具的原文、路径、调用参数和推理只用于本轮，后续历史仅保留用户和可见答复。
            exchange = ([context[-1], {'role': 'assistant', 'content': content}] if agent.used_desktop
                        else [context[-1], *agent.generated])
        except Cancelled:
            state, message = 'cancelled', '本轮生成已停止；已确认启动的游戏任务继续运行。'
        except ProviderError as error:
            state, message = 'error', str(error)
        except Exception as error:
            # 边界保留错误类型，不记录可能带密钥或完整请求的异常正文。
            log.error('对话工作线程异常，类型：%s', type(error).__name__)
            state, message = 'error', '本轮对话发生异常，请重试；游戏任务状态请在运行页面查看。'
        self._emit(self._finished, turn, content, state, message, exchange)

    def _emit(self, signal: Any, *args: Any) -> None:
        """退出后不再接触 Qt 对象，工作线程允许在网络超时后自行退出。"""
        if not self._closed.is_set():
            signal.emit(*args)

    @staticmethod
    def _with_ui_datasets(turn: Turn, name: str, result: dict[str, Any]) -> dict[str, Any]:
        """只在一次工具执行完成后登记；模型只能引用该轮白名单快照。"""
        datasets = turn.datasets.record(name, result)
        return {**result, 'ui_datasets': datasets} if datasets else result

    @Slot(int)
    def _on_miyoushe_changed(self, account: int) -> None:
        if not self._closed.is_set() and account == self._account == self.ctx.current_instance_idx:
            self.miyoushe.reload()

    def _invoke(self, turn: Turn, name: str, arguments: dict[str, Any],
                preview: ToolRequest | None = None) -> dict[str, Any]:
        """等待真实主线程结果；取消和退出可随时中断等待，不使用 sleep 同步。"""
        invocation = Invocation(turn, name, arguments, preview=preview)
        self._emit(self._tool, invocation)
        while not self._closed.is_set() and not turn.cancel.is_set():
            try:
                return invocation.result.result(timeout=0.1)
            except TimeoutError:
                continue
        raise Cancelled()

    @Slot(object, str)
    def _on_stream(self, turn: Turn, text: str) -> None:
        if self._turn is not turn or turn.cancel.is_set():
            return
        remaining = max(0, 120_000 - turn.visible_size)
        overflow = len(text) > remaining
        text = text[:remaining]
        turn.visible_size += len(text)
        turn.partial += text
        if turn.account == self._account and turn.conversation_id == self.current_conversation_id:
            self.delta.emit(text)
        if overflow:
            turn.limit_message = '本轮可见内容超过 120000 字，已停止继续生成；此前正文和组件已保留。'
            self.cancel()

    @staticmethod
    def _archive_ui_text(turn: Turn, text: str) -> None:
        """混排文本到达边界时，末段仍保存在原 content 字段，不能阻断收尾。"""
        try:
            turn.ui.append_text(text)
        except ValueError:
            turn.save_warning = turn.save_warning or '正文较长，末段已单独保存在组件后；此前交互内容仍然保留。'
            log.warning('对话混排文字达到上限，末段使用独立正文保存')

    def _ui_for_save(self, turn: Turn, text: str) -> dict[str, Any] | None:
        """普通聊天不被 UI 归档限制影响；已有组件始终有可保存的快照。"""
        if not turn.ui.document()['components']:
            return None
        self._archive_ui_text(turn, text)
        return turn.ui.document()

    @Slot(object)
    def _on_round_started(self, turn: Turn) -> None:
        """下一轮正文单独流式显示；前文已归入对应工具过程。"""
        if self._active(turn):
            turn.partial = ''
            self.stream_reset.emit()

    @Slot(object, str)
    def _on_progress(self, turn: Turn, text: str) -> None:
        if self._turn is turn and not turn.cancel.is_set() and turn.account == self._account:
            self.status_text = text
            self.status_is_error = False
            self.activity.emit(text)

    @Slot(object, object)
    def _on_sources(self, turn: Turn, sources: list[dict[str, Any]]) -> None:
        """来源经执行边界返回后才进入 UI，不接受回复正文里的任意链接。"""
        if not self._active(turn):
            return
        try:
            validate_sources(sources)
        except ValueError:
            self._fail('检索来源格式无效，未加入来源列表')
            return
        turn.sources = [dict(source) for source in sources]
        self.sources_changed.emit()

    @Slot(object, object)
    def _on_tool_progress(self, turn: Turn, step: dict[str, str]) -> None:
        """先校验再更新；迟到的旧账号进度不能进入新会话。"""
        if self._turn is not turn:
            return
        validate_steps([step])
        index = next((index for index, item in enumerate(turn.tool_steps) if item['id'] == step['id']), None)
        if index is None:
            if len(turn.tool_steps) >= 24:
                return
            step = dict(step)
            if turn.partial:
                self._archive_ui_text(turn, turn.partial)
                step['commentary'] = turn.partial
                turn.partial = ''
                if turn.account == self._account and turn.conversation_id == self.current_conversation_id:
                    self.stream_reset.emit()
            turn.tool_steps.append(step)
        else:
            turn.tool_steps[index].update(step)
        if turn.account == self._account and turn.conversation_id == self.current_conversation_id:
            self.tool_steps_changed.emit()

    def _active(self, turn: Turn) -> bool:
        """提交答案、确认和异步结果共用账号与轮次检查。"""
        return (not self._closed.is_set() and self._turn is turn and not turn.cancel.is_set()
                and turn.account == self._account == self.ctx.current_instance_idx
                and turn.conversation_id == self.current_conversation_id)

    @Slot(object)
    def _on_tool(self, invocation: Invocation) -> None:
        turn = invocation.turn
        if not self._active(turn):
            invocation.result.set_result({'ok': False, 'state': 'cancelled'})
            return
        try:
            if invocation.name in MEMORY_TOOL_NAMES:
                result = turn.memory_tools.execute(invocation.name, invocation.arguments) if turn.memory_tools is not None else {
                    'ok': False, 'error': '本轮长期记忆未启用或暂不可用'}
                invocation.result.set_result(result)
                if result.get('ok') and invocation.name != 'search_memories':
                    self.memory_changed.emit()
                return
            if invocation.name == 'render_ui':
                if self._pending is not None:
                    raise ValueError('已有一个待确认请求，请先处理后再展示新表单')
                previous = {component['component_id'] for component in turn.ui.document()['components']}
                identities = turn.ui.add(invocation.arguments, turn.datasets)
                forms = [component for component in turn.ui.document()['components']
                         if component['component_id'] in identities and component['component_id'] not in previous and component['type'] == 'form'
                         and component['props']['mode'] == 'agent']
                if forms:
                    component = forms[0]
                    self._pending = (uuid4().hex, invocation, UIFormQuestion(deepcopy(component)), time.monotonic() + 600)
                    self.status_text = '这几项想听听你的决定。填好后提交，也可以取消。'
                    self.activity.emit(self.status_text)
                self.ui_changed.emit()
                if not forms:
                    document = turn.ui.document()
                    reused_forms = {component['component_id']: document['states'][component['component_id']]
                                    for component in document['components'] if component['component_id'] in identities
                                    and component['component_id'] in previous and component['type'] == 'form'}
                    invocation.result.set_result({'ok': True, 'state': 'displayed', 'component_ids': identities,
                                                  'previous_forms': reused_forms,
                                                  'message': '组件已展示，本地交互不会发起模型请求或执行任务'})
                return
            if invocation.name == 'show_diagram':
                diagram = parse_diagram(invocation.arguments)
                if len(turn.diagrams) >= 3:
                    raise ValueError('本轮已展示三张图示，请用已有图示继续讲解')
                diagram['id'] = uuid4().hex
                turn.diagrams.append(diagram)
                self.diagrams_changed.emit()
                invocation.result.set_result({'ok': True, 'state': 'displayed', 'diagram_id': diagram['id'],
                                              'message': '图示已展示，点击只切换说明，不授权或执行任务'})
                return
            if invocation.name in READ_TOOL_NAMES:
                self.status_text = '正在查看当前账号的本地记录…'
                self.activity.emit(self.status_text)
                if invocation.name == 'get_task_options':
                    result = self.task_planner.options(turn.account, invocation.arguments)
                elif invocation.name == 'get_task_followup':
                    self.task_tracker.poll()
                    result = self.task_actions.query(self.messages, turn.account, invocation.arguments, turn.task_targets)
                else:
                    result = self.tools.read(invocation.name, invocation.arguments, turn.account)
                    if (invocation.name == 'get_run_result' and not result.get('ok') and
                            self.tools.run_future(invocation.arguments['request_id'], turn.account) is None):
                        result = self.task_actions.query(self.messages, turn.account, invocation.arguments, turn.task_targets)
                invocation.result.set_result(self._with_ui_datasets(turn, invocation.name, result))
                return
            if self._pending is not None:
                raise ValueError('已有一个待确认请求，不能同时执行新的操作')
            if invocation.name in DESKTOP_NAMES:
                request = invocation.preview
                if request is None or request.name != invocation.name or request.account != turn.account:
                    raise ValueError('缺少有效的本机操作预览')
                self._request_approval(invocation, request)
                return
            if invocation.name == 'ask_user_question':
                question = Question.parse(invocation.arguments)
                self._pending = (uuid4().hex, invocation, question, time.monotonic() + 600)
                self.status_text = '有件事想听听你的决定。选好后点「提交回答」，也可以跳过。'
                self.activity.emit(self.status_text)
                self.question_requested.emit(self.pending_question)
                return
            correcting = turn.plan_state == 'correctable' and invocation.name == 'draft_task_plan'
            if (turn.plan_state != 'new' and not correcting
                    and invocation.name in {'draft_task_plan', 'start_task', 'retry_task_item', 'save_schedule'}):
                raise ValueError('本轮已经处理任务清单，不能重复执行或改用其他方式提交')
            if turn.retry_requested and invocation.name in {'retry_task_item', 'start_task', 'draft_task_plan'}:
                raise ValueError('本轮已处理单项重试，不能再提交任务。请告知用户上次操作的结果')
            if invocation.name == 'retry_task_item':
                turn.retry_requested = True
            # 兼容旧模型的启动工具。支持清单的 PC 调度宿主统一走本人确认。
            can_plan = callable(getattr(self.tools.schedules, 'submit_plan', None))
            if invocation.name == 'draft_task_plan' or (invocation.name == 'start_task' and can_plan):
                # 先封住其他提交入口。只有尚未展示清单的参数错误可以纠正一次。
                turn.plan_state = 'closed'
                if not can_plan:
                    raise ValueError('当前宿主不支持一次性清单')
                arguments = invocation.arguments
                if invocation.name == 'start_task':
                    self.tools.validate(invocation.name, arguments)
                    key = arguments['app_id']
                    arguments = {} if key == 'one_dragon' or simple_daily(turn.user_text) else {'app_ids': [key]}
                try:
                    request = self.task_planner.prepare(turn.account, turn.user_text, arguments)
                except PlanInputError as error:
                    if not correcting:
                        turn.plan_state = 'correctable'
                    invocation.result.set_result({'ok': False, 'state': 'invalid_plan', 'error': str(error),
                                                  'can_correct': not correcting})
                    return
            elif invocation.name in TASK_ACTIONS:
                request = self.task_actions.from_tool(turn.account, invocation.name, invocation.arguments, turn.task_targets)
            else:
                request = self.tools.prepare(invocation.name, invocation.arguments, turn.account)
            self._request_approval(invocation, request)
        except ValueError as error:
            invocation.result.set_result({'ok': False, 'error': str(error)})
        except Exception as error:
            log.error('读取对话工具失败，类型：%s', type(error).__name__)
            invocation.result.set_result({'ok': False, 'error': '工具暂不可用，请在相应功能页检查配置与日志'})

    def request_task_action(self, identity: str, request_id: str, index: int, action: str) -> bool:
        """直接处理一条原回执，不向模型发送消息，也不需要 API 密钥。"""
        if self._closed.is_set() or self.busy:
            return False
        if (self.ctx.current_instance_idx != self._account or not self.current_conversation_id or
                identity != f'{self._account}:{self.current_conversation_id}'):
            self._fail('当前账号或对话已切换，请重新选择任务')
            return False
        try:
            request = self.task_actions.from_button(self.messages, self._account, request_id, index, action)
            if action == 'open_task_settings':
                result = self.task_actions.execute(request)
                self.status_text, self.status_is_error = result['message'], False
                self.activity.emit(self.status_text)
                return True
            if self.config.load_error:
                raise ValueError(self.config.load_error)
        except ValueError as error:
            self._fail(str(error))
            return False
        except Exception as error:
            log.error('检查回执操作失败，类型：%s', type(error).__name__)
            self._fail('无法处理这条回执，请检查当前任务和运行报告')
            return False
        turn = Turn(uuid4().hex, self._account, self.current_conversation_id, -1,
                    auto_approve=self.config.auto_approve, local_action=True)
        self._turn = turn
        self.status_is_error = False
        self.busy_changed.emit(True)
        invocation = Invocation(turn, action, {})
        self._request_approval(invocation, request)
        return not invocation.result.done() or bool(invocation.result.result().get('ok'))

    def _request_approval(self, invocation: Invocation, request: ToolRequest) -> None:
        self._pending = (uuid4().hex, invocation, request, time.monotonic() + 300)
        if invocation.turn.auto_approve and request.name not in DESKTOP_NAMES and request.name != 'draft_task_plan':
            self._resolve_approval(self._pending[0], True, automatic=True)
            return
        self.status_text = '操作已准备好，等你确认。'
        self.activity.emit(self.status_text)
        self.approval_requested.emit(self.pending_approval)

    def edit_task_plan(self, request_id: str, revision: int, action: str, value: object) -> bool:
        """主窗口和桌宠共享版本。旧按钮、旧账号、超时后的编辑一律无效。"""
        if not self._pending or self._pending[0] != request_id:
            return False
        _, invocation, request, deadline = self._pending
        if (not isinstance(request, ToolRequest) or request.name != 'draft_task_plan'
                or time.monotonic() >= deadline or not self._active(invocation.turn)):
            return False
        try:
            changed = self.task_planner.edit(request, revision, action, value)
        except (ValueError, OSError) as error:
            self._fail(str(error))
            changed = False
        self.approval_requested.emit(self.pending_approval)
        return changed

    def approve(self, request_id: str, accepted: bool) -> None:
        """明确确认具体操作；旧卡、双击和取消后的确认均不产生副作用。"""
        self._resolve_approval(request_id, accepted)

    def _resolve_approval(self, request_id: str, accepted: bool, *, automatic: bool = False) -> None:
        """两种授权共用执行边界；自动同意不能绕过失效身份与真实结果。"""
        if self._pending is None or self._pending[0] != request_id or not isinstance(self._pending[2], ToolRequest):
            return
        _, invocation, request, deadline = self._pending
        is_plan = request.name == 'draft_task_plan'
        accepted = accepted is True and not (automatic and is_plan)
        if (is_plan and accepted and not invocation.result.done() and self._active(invocation.turn)
                and time.monotonic() < deadline):
            try:
                warning = self.task_planner.recheck(request)
            except (ValueError, OSError) as error:
                warning = str(error)
            if warning:
                self._pending = (uuid4().hex, invocation, request, deadline)
                request.guard.warning = warning
                self.status_text = warning
                self.activity.emit(warning)
                self.approval_requested.emit(self.pending_approval)
                return
        self._pending = None
        self.approval_requested.emit(None)
        if invocation.result.done():
            return
        if request.name in DESKTOP_NAMES:
            # 主线程只返回此次确认，工作线程在执行前重新校验文件和授权，不把确认记录成成功。
            allowed = accepted and not automatic and self._active(invocation.turn) and time.monotonic() < deadline
            invocation.result.set_result({'authorized': allowed})
            return
        if not accepted or not self._active(invocation.turn) or time.monotonic() >= deadline:
            result = {'ok': False, 'state': 'declined', 'message': '用户未确认，此操作没有执行。不要自行重复请求此操作。'}
        else:
            self.status_text = f'{"自动同意，正在" if automatic else "正在"}执行：{request.title}'
            self.activity.emit(self.status_text)
            try:
                if is_plan:
                    result = self.task_planner.execute(request)
                elif request.name in TASK_ACTIONS:
                    result = self.task_actions.execute(request)
                else:
                    result = self.tools.execute(request)
            except ValueError as error:
                result = {'ok': False, 'state': 'not_applied', 'error': str(error)}
            except Exception as error:
                log.error('对话操作失败，类型：%s', type(error).__name__)
                result = {'ok': False, 'state': 'failed', 'error': '操作失败，请查看对应功能页与日志，不要自动重复执行'}
            if automatic:
                result = {**result, 'approval': 'automatic'}
        try:
            account, conversation_id = invocation.turn.account, invocation.turn.conversation_id
            if (request.name in {'start_task', 'retry_task_item', 'draft_task_plan'} and result.get('state') == 'accepted' and result.get('request_id')
                    and self.tools.run_future(result['request_id'], account) is not None):
                receipt = make_receipt(result['request_id'], request.title.removeprefix('启动 '), automatic, result)
                text = receipt_text(receipt)
                index = self.store.append(account, conversation_id, 'system', text, task_receipt=receipt)
                self.task_tracker.track(account, conversation_id, receipt)
                if self._active(invocation.turn) and index == len(self.messages):
                    self.messages.append({'role': 'system', 'state': 'complete', 'content': text, 'task_receipt': receipt})
                    self.tool_steps_changed.emit()
                elif self._active(invocation.turn):
                    self.reload()
            elif is_plan:
                description = ('清单已取消，没有启动任务。' if result.get('state') == 'declined' else
                               result.get('error') or '清单未启动。')
                self.store.append(account, conversation_id, 'system', f'{description}\n{request.details}')
            elif not invocation.turn.local_action:
                self.store.append(account, conversation_id, 'system',
                                  f'{"自动同意 · " if automatic else ""}{request.title}\n{request.details}\n结果：{self.tools.describe_result(result)}')
        except (ValueError, OSError):
            # 操作已经产生真实结果，不能因为审计写失败而让模型再次执行。
            invocation.turn.save_warning = '操作结果已返回，但本地对话记录写入失败，请检查磁盘；不要重复执行此操作'
            self._fail(invocation.turn.save_warning)
        finally:
            if not invocation.result.done():
                invocation.result.set_result(result)
            if invocation.turn.local_action and self._turn is invocation.turn:
                self._turn = None
                self.busy_changed.emit(False)
                if not invocation.turn.save_warning:
                    if result.get('error'):
                        self._fail(result['error'])
                    else:
                        self.status_text = ('已提交单项重试，结果会更新在新回执里。' if result.get('ok') else
                                            '确认已超时，本次没有重试。' if time.monotonic() >= deadline else '已取消重试。')
                        self.activity.emit(self.status_text)
                if result.get('ok'):
                    self.changed.emit()

    @Slot(int, str, object)
    def _receipt_updated(self, account: int, conversation_id: str, receipt: dict[str, Any]) -> None:
        if (self._closed.is_set() or account != self._account or account != self.ctx.current_instance_idx
                or conversation_id != self.current_conversation_id):
            return
        for message in self.messages:
            current = message.get('task_receipt')
            if message['role'] == 'system' and valid_receipt(current) and current['request_id'] == receipt['request_id']:
                message.update(task_receipt=receipt, content=receipt_text(receipt))
                self.receipt_changed.emit(message)
                return

    @Slot(int, str)
    def _receipt_save_failed(self, account: int, conversation_id: str) -> None:
        if account == self._account and conversation_id == self.current_conversation_id:
            warning = '任务记录保存失败，请在运行报告中核对结果，无需重复提交'
            if self._turn and self._turn.account == account and self._turn.conversation_id == conversation_id:
                self._turn.save_warning = warning
            self._fail(warning)

    def answer_question(self, request_id: str, choice_id: str | None, text: str = '') -> bool:
        """只在明确提交后续接 Agent；无效输入保留卡片，旧卡和重复提交无效。"""
        pending = self._pending
        if pending is None or pending[0] != request_id or not isinstance(pending[2], Question):
            return False
        if not self._active(pending[1].turn) or time.monotonic() >= pending[3]:
            self._resolve_question(request_id, {'ok': False, 'state': 'expired', 'message': '提问已失效，不要自动重新提问'})
            return False
        try:
            result = pending[2].answer(choice_id, text)
        except ValueError as error:
            self._fail(str(error))
            return False
        self._resolve_question(request_id, result)
        return True

    def skip_question(self, request_id: str) -> None:
        """跳过不是默认答案，也不授权后续操作。"""
        self._resolve_question(request_id, {'ok': False, 'state': 'skipped',
                                           'message': '用户跳过本次提问，不要猜测答案或重复提出同一个问题'})

    def update_ui_state(self, identity: dict[str, Any], component_id: str, state: dict[str, Any]) -> bool:
        """主窗口、桌宠与历史共用状态写入口，旧账号回调不能污染当前会话。"""
        if (self._closed.is_set() or not isinstance(identity, dict)
                or identity.get('account') != self._account or self._account != self.ctx.current_instance_idx
                or identity.get('conversation_id') != self.current_conversation_id):
            return False
        response_id = identity.get('response_id')
        try:
            turn = self._turn
            if turn is not None and turn.ui.response_id == response_id and self._active(turn):
                component = next((item for item in turn.ui.document()['components'] if item['component_id'] == component_id), None)
                if component is None:
                    return False
                if component['type'] == 'form' and component['props']['mode'] == 'agent':
                    pending = self.pending_ui_form
                    if pending is None or pending['component_id'] != component_id or state.get('status', 'editing') != 'editing':
                        return False
                turn.ui.update(component_id, state)
            else:
                message = next((item for item in self.messages if isinstance(item.get('ui'), dict)
                                and item['ui'].get('response_id') == response_id), None)
                component = next((item for item in message['ui'].get('components', []) if isinstance(item, dict)
                                  and item.get('component_id') == component_id), None) if message else None
                if component is None or component['type'] == 'form' and component['props']['mode'] == 'agent':
                    return False
                message['ui'] = self.store.update_ui_state(self._account, self.current_conversation_id,
                                                           response_id, component_id, state)
            self.ui_changed.emit()
            return True
        except (ValueError, OSError) as error:
            self._fail(str(error))
            self.ui_changed.emit()
            return False

    def submit_ui_form(self, request_id: str, values: dict[str, Any], *, cancelled: bool = False) -> bool:
        """只接受当前等待表单；自动同意不自动填选项、不自动提交。"""
        pending = self._pending
        if pending is None or pending[0] != request_id or not isinstance(pending[2], UIFormQuestion):
            return False
        if not self._active(pending[1].turn) or time.monotonic() >= pending[3]:
            self._resolve_question(request_id, {'ok': False, 'state': 'expired', 'message': '表单已失效，没有提交答案'})
            return False
        try:
            answer = validate_form_values(pending[2].component, values, partial=cancelled)
        except ValueError as error:
            self._fail(str(error))
            return False
        self._resolve_question(request_id, {'ok': not cancelled, 'state': 'skipped' if cancelled else 'answered',
                                           'answer': answer, 'message': '用户取消，没有授权执行任何操作' if cancelled else '用户已明确提交偏好，尚未授权操作'})
        return True

    def _resolve_question(self, request_id: str, result: dict[str, Any]) -> None:
        """先解除唯一等待，再保存可见记录并唤醒工作线程。"""
        pending = self._pending
        if pending is None or pending[0] != request_id or not isinstance(pending[2], (Question, UIFormQuestion)):
            return
        _, invocation, question, _ = pending
        self._pending = None
        self.question_requested.emit(None)
        if isinstance(question, UIFormQuestion):
            component_id = question.component['component_id']
            previous = invocation.turn.ui.document()['states'][component_id]
            status = 'submitted' if result.get('ok') else 'expired' if result.get('state') == 'expired' else 'cancelled'
            invocation.turn.ui.update(component_id, {**previous, 'values': result.get('answer', previous['values']), 'status': status})
            self.ui_changed.emit()
        if invocation.result.done():
            return
        try:
            answer = result.get('answer', result.get('message', '未回答'))
            self.store.append(invocation.turn.account, invocation.turn.conversation_id, 'system',
                              f'蕾米埃尔提问：{question.question}\n你的回答：{answer}')
        except (ValueError, OSError):
            invocation.turn.save_warning = '回答已提交，但本地记录保存失败，请检查磁盘；无需重复提交'
            self._fail(invocation.turn.save_warning)
        invocation.result.set_result(result)
        self.status_text = '收到，接着想一想…' if result.get('ok') else '这次先不作选择，我会保留未知的部分。'
        self.activity.emit(self.status_text)
        if self._active(invocation.turn):
            self.reload()

    def _dismiss_pending(self, state: str) -> None:
        """取消、超时与退出使用同一收尾路径。"""
        if self._pending is None:
            return
        if isinstance(self._pending[2], (Question, UIFormQuestion)):
            self._resolve_question(self._pending[0], {'ok': False, 'state': state,
                                                     'message': '提问已超时或取消，没有选择任何答案；不要自动重复提问'})
        else:
            self.approve(self._pending[0], False)

    def _expire_approval(self) -> None:
        if self._pending is not None and time.monotonic() >= self._pending[3]:
            self._dismiss_pending('expired')

    def cancel(self) -> None:
        """停止生成和待确认请求，不隐式停止另一个系统中的游戏运行。"""
        if self._turn is None:
            return
        self._turn.cancel.set()
        self._dismiss_pending('cancelled')
        if self._turn is None:
            return
        self.status_text = '正在停止生成…已启动的游戏任务不会因此停止。'
        self.status_is_error = False
        self.activity.emit(self.status_text)

    @Slot(object, str, str, str, object)
    def _on_finished(self, turn: Turn, content: str, state: str, message: str,
                     exchange: list[dict[str, Any]]) -> None:
        if self._turn is not turn:
            return
        if turn.limit_message:
            state, message = 'error', turn.limit_message
        elif turn.cancel.is_set():
            state, message = 'cancelled', '本轮生成已停止；已确认启动的游戏任务继续运行。'
        self._dismiss_pending('cancelled')
        self._turn = None
        self._thread = None
        for step in turn.tool_steps:
            if step['state'] in {'running', 'waiting'}:
                step.update(state='cancelled' if state == 'cancelled' else 'failed', detail='本轮已结束，未取得结果')
        ui = self._ui_for_save(turn, content if state == 'complete' else turn.partial or message)
        save_failed = False
        try:
            if state == 'complete':
                self.store.complete(turn.account, turn.conversation_id, turn.user_index, content, exchange,
                                    sources=turn.sources, tool_steps=turn.tool_steps, diagrams=turn.diagrams, ui=ui)
            else:
                self.store.append(turn.account, turn.conversation_id, 'assistant', turn.partial or message, state,
                                  tool_steps=turn.tool_steps, sources=turn.sources, diagrams=turn.diagrams, ui=ui)
            if message and turn.partial:
                self.store.append(turn.account, turn.conversation_id, 'system', message, state)
        except (ValueError, OSError):
            save_failed = True
            message = '回复已生成，但本地记录保存失败，请检查磁盘权限与空间。'
            # 会话不丢掉当前可见答案，即使落盘失败也提供明确反馈。
            if turn.account == self._account:
                self.messages.append({'role': 'assistant', 'content': content or turn.partial or message,
                                      'state': state, 'tool_steps': [dict(step) for step in turn.tool_steps],
                                      'sources': [dict(source) for source in turn.sources], 'diagrams': deepcopy(turn.diagrams),
                                      **({'ui': ui} if ui is not None else {})})
                self.changed.emit()
        else:
            self.reload()
        current_account = turn.account == self._account
        self.status_text = (message or turn.save_warning or '我在，接着说吧。') if current_account else '我在，接着说吧。'
        self.status_is_error = current_account and (state == 'error' or save_failed or bool(turn.save_warning))
        self.busy_changed.emit(False)
        self.activity.emit(self.status_text)
        if state == 'error' and current_account:
            self._fail(message)

    def shutdown(self) -> None:
        """退出不等待网络，也不让迟到的模型请求操作游戏或写入已关闭页面。"""
        if self._closed.is_set():
            return
        try:
            self.cancel()
            self.task_tracker.close()
            self.miyoushe.shutdown()
            if self._turn is not None:
                turn = self._turn
                for step in turn.tool_steps:
                    if step['state'] in {'running', 'waiting'}:
                        step.update(state='cancelled', detail='应用已退出，本次调用中断')
                ui = self._ui_for_save(turn, turn.partial or '应用已退出，本轮生成中断。')
                self.store.append(turn.account, turn.conversation_id, 'assistant',
                                  turn.partial or '应用已退出，本轮生成中断。', 'cancelled',
                                  tool_steps=turn.tool_steps, sources=turn.sources, diagrams=turn.diagrams,
                                  ui=ui)
        except (ValueError, OSError):
            log.error('退出时无法保存被中断的对话')
        finally:
            self._closed.set()
            self._timer.stop()
            self._turn = None
