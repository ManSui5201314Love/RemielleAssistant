"""对话发起的任务在原消息内更新。这里只读取提交结果，不调用模型或启动游戏。"""
from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, Signal, Slot

from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult,
)
from one_dragon.utils.log_utils import log
from zzz_od.ai.game_tools import GameTools
from zzz_od.ai.storage import ConversationStore
from zzz_od.ai.task_receipt import ACTIVE, make_receipt, receipt_text, valid_receipt


@dataclass(slots=True)
class _Tracked:
    account: int
    conversation_id: str
    future: Future[ApplicationRunResult]
    receipt: dict[str, Any]


class ChatTaskTracker(QObject):
    """使用对话宿主原有主线程计时器，只观察仍有对应操作记录的请求。"""

    updated = Signal(int, str, object)
    save_failed = Signal(int, str)

    def __init__(self, tools: GameTools, store: ConversationStore, parent: QObject) -> None:
        super().__init__(parent)
        self.tools: GameTools = tools
        self.store: ConversationStore = store
        self._pending: dict[str, _Tracked] = {}

    def track(self, account: int, conversation_id: str, receipt: dict[str, Any]) -> None:
        request_id = receipt['request_id']
        future = self.tools.run_future(request_id, account)
        if future is not None:
            self._pending[request_id] = _Tracked(account, conversation_id, future, receipt)

    def discard(self, account: int, conversation_id: str | None = None) -> None:
        """删除后取消跟踪，原本已受理的游戏任务遵守已有停止规则。"""
        for key, item in tuple(self._pending.items()):
            if item.account == account and (conversation_id is None or conversation_id == item.conversation_id):
                del self._pending[key]
        if conversation_id is None:
            self.tools.forget_account(account)

    def close(self) -> None:
        self.poll()
        self._pending.clear()

    @Slot()
    def poll(self) -> None:
        for key, item in tuple(self._pending.items()):
            if self.tools.run_future(key, item.account) is not item.future:
                self._pending.pop(key, None)
                continue
            old = item.receipt
            try:
                data = self.tools.run_result(key, item.account)
                if data.get('state') == 'running' and not data.get('phase'):
                    continue
                if not data.get('report_id'):
                    data['report_id'] = old['report_id']
                updated = make_receipt(key, old['title'], old['automatic'], data)
            except (ValueError, TypeError, KeyError, AttributeError, RuntimeError) as error:
                log.error('无法核对聊天任务结果，类型：%s', type(error).__name__)
                updated = make_receipt(key, old['title'], old['automatic'], {
                    'state': 'unknown', 'status': '无法读取本次执行结果，请查看运行报告',
                    'report_id': old['report_id'],
                })
            if updated == old:
                continue
            finished = updated['state'] not in ACTIVE
            if finished:
                self._pending.pop(key, None)
            item.receipt = updated
            # 仅在首次取得报告编号和收到终态时写盘，避免每次状态变化都重写长会话。
            if finished or updated['report_id'] and not old['report_id']:
                try:
                    if not self.store.update_task_receipt(item.account, item.conversation_id, updated):
                        self._pending.pop(key, None)
                        continue
                except (ValueError, OSError) as error:
                    log.error('任务回执保存失败，类型：%s', type(error).__name__)
                    self.save_failed.emit(item.account, item.conversation_id)
            self.updated.emit(item.account, item.conversation_id, updated)

    def restore(self, account: int, conversation_id: str, messages: list[dict[str, Any]]) -> None:
        """重开历史只认本机提交或同一份报告。失联不推测完成，也不重跑。"""
        for message in messages:
            old = message.get('task_receipt')
            if message['role'] != 'system' or not valid_receipt(old) or old['state'] not in ACTIVE:
                continue
            key = old['request_id']
            tracked = self._pending.get(key)
            if tracked and (tracked.account, tracked.conversation_id) == (account, conversation_id):
                receipt = tracked.receipt
            else:
                result = self.tools.restore_result(key, account, old['report_id'])
                receipt = make_receipt(key, old['title'], old['automatic'], result)
            message.update(task_receipt=receipt, content=receipt_text(receipt))
