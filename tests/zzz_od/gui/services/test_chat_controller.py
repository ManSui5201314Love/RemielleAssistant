"""原生对话的主线程工具、确认、取消与账号切换回归。"""
import os
import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QThread
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from zzz_od.ai.game_tools import ToolRequest
from zzz_od.ai.provider import Cancelled, Reply, ToolCall
from zzz_od.gui.services.chat_controller import ChatController


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def until(app, predicate):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        QTest.qWait(5)
    assert predicate(), 'Qt 工作线程没有在期限内返回'


@pytest.fixture
def controller(app, tmp_path):
    ctx = SimpleNamespace(current_instance_idx=1)
    controller = ChatController(ctx, SimpleNamespace(), root=tmp_path)
    yield controller
    controller.shutdown()
    app.processEvents()


def provider(controller, replies):
    iterator = iter(replies)
    def factory(key, model, intensity):
        assert key == 'offline-test-key'
        class Fake:
            def complete(self, messages, tools, cancel, delta):
                reply = next(iterator)
                if callable(reply):
                    return reply(cancel, delta)
                if reply.content:
                    delta(reply.content)
                return reply
        return Fake()
    controller._provider_factory = Mock(side_effect=factory)
    assert controller.save_settings('v4', 'high', 'offline-test-key')


def test_no_network_on_construction_and_missing_key_is_actionable(controller):
    assert not controller.busy
    controller._provider_factory = Mock(side_effect=ValueError('请先保存密钥'))
    assert not controller.send('你好')
    assert '密钥' in controller.status_text
    assert controller.conversations == []


def test_stream_and_history_survive_restart_without_key_in_plaintext(controller, app):
    provider(controller, [Reply('你好，我在。')])
    assert controller.send('你好')
    until(app, lambda: not controller.busy)
    assert [m['content'] for m in controller.messages] == ['你好', '你好，我在。']
    content = b''.join(path.read_bytes() for path in controller.root.rglob('*') if path.is_file())
    assert b'offline-test-key' not in content
    restored = ChatController(controller.ctx, SimpleNamespace(), root=controller.root)
    try:
        assert restored.messages[-1]['content'] == '你好，我在。'
    finally:
        restored.shutdown()


def test_two_turns_and_restart_keep_complete_thinking_tool_protocol(controller, app):
    seen = []
    class StrictProvider:
        def complete(self, messages, tools, cancel, delta):
            seen.append(messages)
            assert tools
            if len(seen) == 1:
                return Reply('', [ToolCall('read1', 'get_account_state', '{}')], '中间协议推理')
            assistants = [item for item in messages if item['role'] == 'assistant']
            assert assistants[0]['reasoning_content'] == '中间协议推理'
            assert any(item.get('tool_call_id') == 'read1' for item in messages)
            if len(seen) == 2:
                return Reply('先前的任务记录', reasoning='终结协议推理')
            assert assistants[-1]['reasoning_content'] == '终结协议推理'
            assert messages[-1] == {'role': 'user', 'content': '接着说'}
            return Reply('继续聊吧', reasoning='第二轮推理')
    assert controller.save_settings('v4', 'high', 'offline-test-key')
    controller._provider_factory = lambda *args: StrictProvider()
    controller.tools.read = Mock(return_value={'ok': True, 'state': 'idle'})
    assert controller.send('先看记录')
    until(app, lambda: not controller.busy)
    assert controller.messages[-1]['content'] == '先前的任务记录'
    restored = ChatController(controller.ctx, SimpleNamespace(), root=controller.root,
                              provider_factory=lambda *args: StrictProvider())
    try:
        assert restored.send('接着说')
        until(app, lambda: not restored.busy)
        assert restored.messages[-1]['content'] == '继续聊吧'
        assert len(seen) == 3
        assert all('推理' not in item['content'] for item in restored.messages)
        raw = b''.join(path.read_bytes() for path in restored.root.rglob('*.json'))
        assert '终结协议推理'.encode() not in raw
    finally:
        restored.shutdown()


def test_tools_and_approved_action_only_execute_on_qt_main_thread(controller, app):
    provider(controller, [Reply('', [ToolCall('c1', 'get_account_state', '{}')]),
                          Reply('', [ToolCall('c2', 'start_task', '{"app_id":"daily"}')]),
                          Reply('请求已受理，任务还在运行。')])
    def read(*args):
        assert QThread.currentThread() == app.thread()
        return {'ok': True, 'state': 'idle'}
    def execute(request):
        assert QThread.currentThread() == app.thread()
        return {'ok': True, 'state': 'accepted'}
    controller.tools.read = Mock(side_effect=read)
    controller.tools.prepare = Mock(return_value=ToolRequest('start_task', {'app_id': 'daily'}, 1, '启动日常', '账号1，日常任务'))
    controller.tools.execute = Mock(side_effect=execute)
    assert controller.send('帮我运行日常')
    until(app, lambda: controller.pending_approval is not None)
    controller.tools.execute.assert_not_called()
    request_id = controller.pending_approval['id']
    controller.approve(request_id, True)
    controller.approve(request_id, True)
    until(app, lambda: not controller.busy)
    controller.tools.execute.assert_called_once()
    assert any('accepted' in item['content'] for item in controller.messages if item['role'] == 'system')
    assert '还在运行' in controller.messages[-1]['content']


def test_cancel_pending_confirmation_and_account_change_do_not_execute(controller, app):
    provider(controller, [Reply('', [ToolCall('c1', 'start_task', '{"app_id":"daily"}')]), Reply('没有执行。')])
    controller.tools.prepare = Mock(return_value=ToolRequest('start_task', {}, 1, '启动', '原账号任务'))
    controller.tools.execute = Mock()
    controller.send('开始')
    until(app, lambda: controller.pending_approval is not None)
    old_id = controller.pending_approval['id']
    controller.ctx.current_instance_idx = 2
    controller.account_changed()
    controller.approve(old_id, True)
    until(app, lambda: not controller.busy)
    controller.tools.execute.assert_not_called()
    assert controller.messages == []
    old = controller.store.list(1)[0]
    history = controller.store.load(1, old['id'])['messages']
    assert history[-1]['state'] == 'cancelled'
    assert controller.store.list(2) == []


def test_cancel_and_shutdown_release_generation_without_stopping_game(controller, app):
    entered = Event()
    def waiting(cancel, delta):
        delta('未完成')
        entered.set()
        cancel.wait(3)
        if cancel.is_set():
            raise Cancelled()
        return Reply('不应该到这里')
    provider(controller, [waiting])
    controller.send('思考')
    until(app, entered.is_set)
    controller.cancel()
    until(app, lambda: not controller.busy)
    assert controller.messages[-1]['state'] == 'cancelled'
    assert not hasattr(controller.ctx, 'run_context')
    controller.shutdown()
    assert not controller.send('再来')


def test_rejection_is_reported_to_model_without_executing(controller, app):
    provider(controller, [Reply('', [ToolCall('c1', 'start_task', '{"app_id":"daily"}')]), Reply('好，没有执行。')])
    controller.tools.prepare = Mock(return_value=ToolRequest('start_task', {}, 1, '启动', '原账号任务'))
    controller.tools.execute = Mock()
    controller.send('开始')
    until(app, lambda: controller.pending_approval is not None)
    controller.approve(controller.pending_approval['id'], False)
    until(app, lambda: not controller.busy)
    controller.tools.execute.assert_not_called()
    assert any('declined' in message['content'] for message in controller.messages)
