"""真实 Qt 控制器接收工具，只有明确提交才续接 Agent。"""
import json
import os
import time
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from zzz_od.ai.provider import Reply, ToolCall
from zzz_od.gui.services.chat_controller import ChatController, Turn


@pytest.fixture
def controller(tmp_path):
    app = QApplication.instance() or QApplication([])
    host = ChatController(SimpleNamespace(current_instance_idx=1), SimpleNamespace(), root=tmp_path)
    host.secrets.save('offline-key')
    yield host, app
    host.shutdown()
    app.processEvents()


def until(app, check):
    deadline = time.monotonic() + 5
    while not check() and time.monotonic() < deadline:
        app.processEvents()
        QTest.qWait(5)
    assert check()


def tools_for(component):
    return json.dumps({'schema_version': 1, 'layout': 'vertical', 'components': [component]}, ensure_ascii=False)


def test_render_tool_mixes_text_preserves_state_and_never_calls_game_tools(controller):
    host, app = controller
    calls = []
    component = {'component_id': 'roles', 'type': 'tabs', 'title': '分工', 'props': {'items': [
        {'id': 'a', 'label': '击破', 'content': '说明 A'}, {'id': 'b', 'label': '支援', 'content': '说明 B'}]}}
    class Provider:
        def complete(self, messages, tools, cancel, delta):
            calls.append(messages)
            assert any(tool['function']['name'] == 'render_ui' for tool in tools), '工具未接入 Agent'
            if len(calls) == 1:
                delta('先看分工。')
                return Reply('先看分工。', [ToolCall('ui1', 'render_ui', tools_for(component))], 'private-thought')
            if len(calls) == 2:
                assert 'displayed' in messages[-1]['content']
                delta('最后的结论。')
                return Reply('最后的结论。', reasoning='private-thought-2')
            pytest.fail('本地交互不应再次请求模型')
    host._provider_factory = lambda *args: Provider()
    assert host.send('讲讲分工')
    until(app, lambda: not host.busy)
    assert not host.status_is_error, host.status_text
    message = host.messages[-1]
    assert [block['kind'] for block in message['ui']['blocks']] == ['text', 'components', 'text']
    identity = {'account': 1, 'conversation_id': host.current_conversation_id, 'response_id': message['ui']['response_id']}
    assert host.update_ui_state(identity, 'roles', {'selected': 'b'})
    assert len(calls) == 2
    assert host.messages[-1]['ui']['states']['roles']['selected'] == 'b'
    host.ctx.current_instance_idx = 2
    host.account_changed()
    assert not host.update_ui_state(identity, 'roles', {'selected': 'a'})


def test_agent_form_uses_existing_wait_and_explicit_submit(controller):
    host, app = controller
    component = {'component_id': 'preference', 'type': 'form', 'title': '你的目标', 'props': {'mode': 'agent', 'fields': [
        {'id': 'goal', 'type': 'single', 'label': '目标', 'required': True,
         'options': [{'id': 'a', 'label': '养成'}, {'id': 'b', 'label': '每日'}]}]}}
    calls = []
    class Provider:
        def complete(self, messages, tools, cancel, delta):
            calls.append(messages)
            if len(calls) == 1:
                return Reply('', [ToolCall('form1', 'render_ui', tools_for(component))])
            assert json.loads(messages[-1]['content'])['answer']['goal'] == 'a'
            return Reply('收到，先讨论养成。')
    host._provider_factory = lambda *args: Provider()
    assert hasattr(host, 'pending_ui_form'), '尚未实现共享表单等待'
    assert host.send('帮我安排')
    until(app, lambda: host.pending_ui_form is not None)
    request = host.pending_ui_form
    assert host.busy and len(calls) == 1
    assert not host.submit_ui_form(request['id'], {})
    assert host.pending_ui_form['id'] == request['id']
    assert host.submit_ui_form(request['id'], {'goal': 'a'})
    assert not host.submit_ui_form(request['id'], {'goal': 'b'})
    until(app, lambda: not host.busy)
    assert not host.status_is_error, host.status_text
    assert host.messages[-1]['ui']['states']['preference']['status'] == 'submitted'


@pytest.mark.parametrize('batch', [False, True])
@pytest.mark.parametrize('cancelled', [False, True])
def test_completed_form_is_not_reopened_by_layout_or_batch_change(controller, batch, cancelled):
    host, app = controller
    form = {'component_id': 'f', 'type': 'form', 'title': '目标', 'props': {'mode': 'agent', 'fields': [
        {'id': 'goal', 'type': 'text', 'label': '目标', 'required': True}]}}
    second = {'schema_version': 1, 'layout': 'columns', 'components': [form]}
    if batch:
        second['components'].append({'component_id': 'next', 'type': 'tabs', 'title': '后续说明', 'props': {'items': [
            {'id': 'a', 'label': '甲', 'content': '说明甲'}, {'id': 'b', 'label': '乙', 'content': '说明乙'}]}})
    calls = []
    class Provider:
        def complete(self, messages, tools, cancel, delta):
            calls.append(messages)
            if len(calls) == 1:
                return Reply('', [ToolCall('first', 'render_ui', tools_for(form))])
            if len(calls) == 2:
                return Reply('', [ToolCall('second', 'render_ui', json.dumps(second))])
            return Reply('按已经收到的选择继续。')
    host._provider_factory = lambda *args: Provider()
    assert host.send('先问目标')
    until(app, lambda: host.pending_ui_form is not None)
    assert host.submit_ui_form(host.pending_ui_form['id'], {'goal': '养成'}, cancelled=cancelled)
    until(app, lambda: len(calls) >= 3 or host.pending_ui_form is not None)
    assert host.pending_ui_form is None, '已经结束的表单不能重新等待'
    until(app, lambda: not host.busy)
    assert host.messages[-1]['ui']['states']['f']['status'] == ('cancelled' if cancelled else 'submitted')


@pytest.mark.parametrize('finish', ['error', 'cancelled', 'complete', 'shutdown'])
@pytest.mark.parametrize('with_ui', [False, True])
def test_large_archived_text_does_not_break_finishing_or_shutdown(controller, finish, with_ui):
    host, _ = controller
    host.new_conversation()
    index, _ = host.store.begin(1, host.current_conversation_id, '长回答')
    turn = Turn('opaque-existing-id', 1, host.current_conversation_id, index)
    turn.ui.append_text('x' * 120_000)
    if with_ui:
        turn.ui.add({'schema_version': 1, 'layout': 'vertical', 'components': [{
            'component_id': 'roles', 'type': 'tabs', 'title': '分工', 'props': {'items': [
                {'id': 'a', 'label': '甲', 'content': '甲'}, {'id': 'b', 'label': '乙', 'content': '乙'}]}}]})
    turn.partial = '最后一段仍需保存'
    host._turn = turn
    if finish == 'shutdown':
        host.shutdown()
        assert host._closed.is_set()
        assert not host._timer.isActive()
    else:
        exchange = [{'role': 'user', 'content': '长回答'}, {'role': 'assistant', 'content': turn.partial, 'reasoning_content': ''}]
        host._on_finished(turn, turn.partial, finish, '' if finish == 'complete' else '测试结束', exchange)
        assert not host.busy
    messages = host.store.load(1, host.current_conversation_id)['messages']
    assert any(message['role'] == 'assistant' and '最后一段' in message['content'] for message in messages)
    if with_ui:
        assert next(message for message in messages if message['role'] == 'assistant')['ui']['components']


def test_stream_size_limit_stops_cleanly_and_saves_bounded_partial_text(controller):
    host, _ = controller
    host.new_conversation()
    index, _ = host.store.begin(1, host.current_conversation_id, '大输出')
    turn = Turn('legacy-id', 1, host.current_conversation_id, index)
    host._turn = turn
    host._on_stream(turn, 'x' * 120_001)
    assert turn.cancel.is_set()
    host._on_finished(turn, '', 'cancelled', '', [])
    answer = next(item for item in host.messages if item['role'] == 'assistant')
    assert len(answer['content']) == 120_000
    assert answer['state'] == 'error'
    assert not host.busy
