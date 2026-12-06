"""正式控制器跨会话使用记忆，并拒绝旧账号请求和不可信来源。"""
import json
import os
import time
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from zzz_od.ai.provider import Reply, ToolCall
from zzz_od.gui.services.chat_controller import ChatController, Invocation, Turn


@pytest.fixture
def host(tmp_path):
    app = QApplication.instance() or QApplication([])
    controller = ChatController(SimpleNamespace(current_instance_idx=1), SimpleNamespace(), root=tmp_path)
    controller.secrets.save('offline-key')
    yield controller, app
    controller.shutdown()
    app.processEvents()


def until(app, predicate):
    deadline = time.monotonic() + 5
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        QTest.qWait(5)
    assert predicate()


def test_memory_tools_save_current_user_fact_and_recall_in_new_conversation(host):
    controller, app = host
    requests = []
    class Provider:
        def complete(self, messages, tools, cancel, delta):
            requests.append(messages)
            assert any(tool['function']['name'] == 'remember_memory' for tool in tools)
            if len(requests) == 1:
                return Reply('', [ToolCall('m1', 'remember_memory', json.dumps({
                    'kind': 'address', 'topic': '称呼', 'text': '以后叫我共犯小姐',
                    'evidence': '以后叫我共犯小姐'}, ensure_ascii=False))])
            if len(requests) == 2:
                assert json.loads(messages[-1]['content'])['ok']
                return Reply('好呀，共犯小姐。')
            assert '以后叫我共犯小姐' in messages[0]['content']
            return Reply('我在，共犯小姐。')
    controller._provider_factory = lambda *args: Provider()
    assert controller.send('以后叫我共犯小姐')
    until(app, lambda: not controller.busy)
    assert not controller.status_is_error, controller.status_text
    assert controller.memory_snapshot()['entries'][0]['text'] == '以后叫我共犯小姐'
    controller.new_conversation()
    assert controller.send('晚上好')
    until(app, lambda: not controller.busy)
    assert len(requests) == 3
    assert controller.messages[-1]['content'] == '我在，共犯小姐。'


def test_memory_disable_changes_context_and_removes_write_tools(host):
    controller, app = host
    state = controller.memory_snapshot()
    assert controller.set_memory_enabled(1, state['revision'], False)
    class Provider:
        def complete(self, messages, tools, cancel, delta):
            assert '用户已关闭' in messages[0]['content']
            assert not any(tool['function']['name'] == 'remember_memory' for tool in tools)
            return Reply('我在。')
    controller._provider_factory = lambda *args: Provider()
    assert controller.send('你好')
    until(app, lambda: not controller.busy)
    assert not controller.status_is_error, controller.status_text


def test_old_account_mutation_and_cancelled_tool_cannot_save_memory(host):
    controller, app = host
    old = controller.memory_snapshot()
    controller.ctx.current_instance_idx = 2
    controller.account_changed()
    assert not controller.set_memory_enabled(1, old['revision'], False)
    turn = Turn('offline-turn', 1, 'a' * 32, 0)
    turn.cancel.set()
    controller._turn = turn
    request = Invocation(turn, 'remember_memory', {'kind': 'preference', 'topic': '饮品',
                         'text': '喜欢茶', 'evidence': '喜欢茶'})
    controller._on_tool(request)
    assert request.result.result()['ok'] is False
    assert controller.memory_snapshot()['entries'] == []
    controller._turn = None


def test_corrupt_memory_does_not_break_ordinary_chat_or_overwrite_file(host):
    controller, app = host
    root = controller.root / 'ai/memory'
    root.mkdir(parents=True)
    path = root / '01.bin'
    path.write_bytes(b'broken-memory')
    class Provider:
        def complete(self, messages, tools, cancel, delta):
            assert '长期记忆暂不可用' in messages[0]['content']
            return Reply('那就接着说吧。')
    controller._provider_factory = lambda *args: Provider()
    assert controller.send('今天想聊聊天')
    until(app, lambda: not controller.busy)
    assert controller.messages[-1]['content'] == '那就接着说吧。'
    assert path.read_bytes() == b'broken-memory'
    assert controller.memory_snapshot()['error']
