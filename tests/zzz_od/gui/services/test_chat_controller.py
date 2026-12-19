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


@pytest.mark.parametrize('logged_in', [True, False])
def test_daily_brief_combines_main_thread_state_and_notes_without_starting(controller, app, logged_in):
    import json
    local = {'ok': True, 'account': {'index': 1, 'name': '测试账号'}, 'partial': False,
             'sections': {'tasks': {'ok': True, 'data': []}, 'history': {'ok': True, 'data': []}}}
    def read(name, arguments, account):
        assert QThread.currentThread() == controller.thread()
        assert (name, arguments, account) == ('get_account_state', {'section': 'daily'}, 1)
        return local
    controller.tools.read = Mock(side_effect=read)
    controller.tools.prepare = Mock()
    controller.tools.execute = Mock()
    notes = ({'ok': True, 'energy': {'current': 180, 'maximum': 240}, 'observed_at': '2026-12-10T12:00:00+08:00'}
             if logged_in else {'ok': False, 'state': 'not_logged_in', 'error': '请扫码登录'})
    controller._miyoushe_service.query = Mock(return_value=notes)
    captured = []
    def answer(cancel, delta):
        return Reply('根据刚才的账号摘要来安排。')
    class Fake:
        def complete(self, messages, tools, cancel, delta):
            if messages[-1]['role'] == 'user':
                return Reply('', [ToolCall('daily-brief', 'get_account_state', '{"section":"daily"}')])
            captured.append(json.loads(messages[-1]['content']))
            return answer(cancel, delta)
    controller._provider_factory = lambda *args: Fake()
    controller.save_settings('v4', 'high', 'offline-test-key')
    assert controller.send('今天这个号该做什么？')
    until(app, lambda: not controller.busy)
    assert captured[0]['sections']['miyoushe']['ok'] is logged_in
    assert captured[0]['partial'] is (not logged_in)
    assert captured[0]['sections']['tasks'] == local['sections']['tasks']
    controller._miyoushe_service.query.assert_called_once()
    assert controller._miyoushe_service.query.call_args.args[:3] == (1, 'get_miyoushe_notes', {})
    controller.tools.prepare.assert_not_called()
    controller.tools.execute.assert_not_called()


@pytest.mark.parametrize('action', ['cancel', 'account'])
def test_daily_brief_discards_late_notes_after_cancel_or_account_change(controller, app, action):
    entered, released = Event(), Event()
    controller.tools.read = Mock(return_value={'ok': True, 'partial': False, 'sections': {}})
    def notes(*args):
        entered.set()
        assert released.wait(2)
        return {'ok': True, 'energy': {'current': 123, 'maximum': 240}}
    controller._miyoushe_service.query = Mock(side_effect=notes)
    replies = []
    class Fake:
        def complete(self, messages, tools, cancel, delta):
            replies.append(messages)
            return Reply('', [ToolCall('daily-late', 'get_account_state', '{"section":"daily"}')])
    controller._provider_factory = lambda *args: Fake()
    controller.save_settings('v4', 'high', 'offline-test-key')
    assert controller.send('今天这个号该做什么？')
    until(app, entered.is_set)
    try:
        if action == 'cancel':
            controller.cancel()
        else:
            controller.ctx.current_instance_idx = 2
            controller.reload()
    finally:
        released.set()
    until(app, lambda: not controller.busy)
    assert len(replies) == 1
    assert not any('123' in str(message.get('content')) for message in controller.messages)


def test_no_network_on_construction_and_missing_key_is_actionable(controller):
    assert not controller.busy
    controller._provider_factory = Mock(side_effect=ValueError('请先保存密钥'))
    assert not controller.send('你好')
    assert '密钥' in controller.status_text
    assert controller.conversations == []
    assert controller.status_is_error


@pytest.mark.parametrize('finish', ['error', 'cancelled', 'shutdown'])
def test_sources_survive_interrupted_reply_and_restart(controller, app, finish):
    from zzz_od.ai.provider import ProviderError
    source = {'id': 'web1', 'url': 'https://example.com/news', 'title': '公告',
              'published_at': None, 'retrieved_at': '2026-12-04T20:00:00+08:00'}
    entered = Event()
    def interrupted(cancel, delta):
        delta('已经查到来源')
        entered.set()
        if finish == 'error':
            raise ProviderError('账户余额不足')
        cancel.wait(3)
        raise Cancelled()
    provider(controller, [Reply('', [ToolCall('search', 'web_search', '{"query":"绝区零公告"}')]), interrupted])
    controller._web_factory = Mock(return_value=SimpleNamespace(sources=[source], execute=Mock(return_value={'ok': True})))
    assert controller.send('查一下公告')
    until(app, lambda: entered.is_set() and (finish == 'error' and not controller.busy or controller.sources == [source]))
    if finish == 'shutdown':
        controller.shutdown()
    elif finish == 'cancelled':
        controller.cancel()
    until(app, lambda: not controller.busy)
    restored = ChatController(controller.ctx, SimpleNamespace(), root=controller.root)
    try:
        assert restored.sources == [source]
        assert restored.messages[-1]['state'] in {'error', 'cancelled'}
    finally:
        restored.shutdown()


def test_miyoushe_tools_use_current_account_in_worker_and_share_ui_snapshot(controller, app):
    from zzz_od.miyoushe.models import Credentials, Role
    auth = Credentials('123456', 'a' * 32, {'ltoken': 'private-session', 'ltuid': '123456'})
    controller.miyoushe.service.bind(1, auth, [Role('100000001', 'prod_gf_cn', '共犯', '官服', 60)])
    def notes(*args):
        assert QThread.currentThread() != app.thread()
        return {'energy': {'current': 180, 'maximum': 240}}
    controller.miyoushe.service.client.notes = Mock(side_effect=notes)
    controller.miyoushe.service.client.prepare_notes_credentials = Mock(side_effect=lambda auth, cancel, force=False: auth)
    seen = []
    class Fake:
        def complete(self, messages, tools, cancel, delta):
            assert {'get_miyoushe_account', 'get_miyoushe_notes'} <= {tool['function']['name'] for tool in tools}
            if not seen:
                seen.append(True)
                return Reply('', [ToolCall('mys', 'get_miyoushe_notes', '{}')])
            result = next(message['content'] for message in reversed(messages) if message['role'] == 'tool')
            assert '180' in result and 'private-session' not in result and 'ltoken' not in result
            return Reply('米游社便笺电量为 180 / 240。')
    controller._provider_factory = lambda *args: Fake()
    controller.secrets.save('offline-test-key')
    assert controller.send('看看米游社电量')
    until(app, lambda: not controller.busy)
    assert controller.messages[-1]['tool_steps'][0]['name'] == 'get_miyoushe_notes'
    assert '180' in controller.messages[-1]['tool_steps'][0]['detail']
    assert controller.miyoushe.notes['energy']['current'] == 180
    controller.ctx.current_instance_idx = 2
    controller.account_changed()
    assert controller.miyoushe.account == 2
    assert controller.miyoushe.snapshot['state'] == 'not_logged_in'


def test_miyoushe_unbound_query_is_an_explicit_failure(controller, app):
    provider(controller, [Reply('', [ToolCall('mys', 'get_miyoushe_notes', '{}')]), Reply('请先扫码登录。')])
    assert controller.send('查询米游社便笺')
    until(app, lambda: not controller.busy)
    step = controller.messages[-1]['tool_steps'][0]
    assert step['state'] == 'failed'
    assert '扫码' in step['detail']


def test_tool_failures_and_accepted_state_remain_visible_after_restart(controller, app):
    provider(controller, [Reply('', [ToolCall('read', 'get_account_state', '{}')]),
                          Reply('', [ToolCall('start', 'start_task', '{"app_id":"daily"}')]),
                          Reply('已受理，请在运行页查看最终结果。')])
    controller.tools.read = Mock(return_value={'ok': False, 'error': '本地记录无法读取'})
    controller.tools.prepare = Mock(return_value=ToolRequest('start_task', {}, 1, '启动日常', '账号 1'))
    controller.tools.execute = Mock(return_value={'ok': True, 'state': 'accepted'})
    assert controller.send('查看并启动')
    until(app, lambda: controller.pending_approval is not None)
    assert controller.tool_steps[0]['state'] == 'failed'
    assert controller.tool_steps[-1]['state'] == 'waiting'
    controller.approve(controller.pending_approval['id'], True)
    until(app, lambda: not controller.busy)
    steps = controller.messages[-1]['tool_steps']
    assert steps[0]['detail'] == '本地记录无法读取'
    assert steps[1]['state'] == 'accepted'
    restored = ChatController(controller.ctx, SimpleNamespace(), root=controller.root)
    try:
        assert restored.messages[-1]['tool_steps'] == steps
    finally:
        restored.shutdown()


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


def test_auto_approval_executes_once_on_main_thread_and_records_real_accepted_state(controller, app):
    provider(controller, [Reply('', [ToolCall('a', 'start_task', '{"app_id":"daily"}')]),
                          Reply('', [ToolCall('b', 'start_task', '{"app_id": "daily"}')]),
                          Reply('请求已受理，任务尚未完成。')])
    assert controller.save_settings('v4-pro', 'max', auto_approve=True)
    assert controller.settings['auto_approve'] is True
    restored = ChatController(controller.ctx, SimpleNamespace(), root=controller.root)
    assert restored.settings['auto_approve'] is True
    restored.shutdown()
    controller.tools.prepare = Mock(return_value=ToolRequest('start_task', {}, 1, '启动日常', '当前账号'))
    def execute(request):
        assert QThread.currentThread() == app.thread()
        return {'ok': True, 'state': 'accepted'}
    controller.tools.execute = Mock(side_effect=execute)
    visible_approvals = []
    controller.approval_requested.connect(lambda pending: visible_approvals.append(pending) if pending else None)
    assert controller.send('运行日常')
    until(app, lambda: not controller.busy)
    controller.tools.prepare.assert_called_once()
    controller.tools.execute.assert_called_once()
    assert visible_approvals == [] and controller.pending_approval is None
    steps = controller.messages[-1]['tool_steps']
    assert steps[0]['state'] == 'accepted' and '自动同意' in steps[0]['detail']
    assert '尚未' in steps[0]['detail']
    assert any('自动同意' in item['content'] for item in controller.messages if item['role'] == 'system')


@pytest.mark.parametrize('failure', ['invalid', 'changed_account', 'cancelled', 'execute_error'])
def test_auto_approval_keeps_validation_identity_cancel_and_error_boundaries(controller, app, failure):
    provider(controller, [Reply('', [ToolCall('a', 'start_task', '{"app_id":"daily"}')]), Reply('没有成功执行。')])
    assert controller.save_settings('v4', 'high', auto_approve=True)
    def prepare(*args):
        if failure == 'invalid':
            raise ValueError('任务未设置')
        if failure == 'changed_account':
            controller.ctx.current_instance_idx = 2
        if failure == 'cancelled':
            controller.cancel()
        return ToolRequest('start_task', {}, 1, '启动日常', '当前账号')
    controller.tools.prepare = Mock(side_effect=prepare)
    controller.tools.execute = Mock(side_effect=RuntimeError('private failure'))
    assert controller.send('运行日常')
    until(app, lambda: not controller.busy)
    if failure == 'execute_error':
        controller.tools.execute.assert_called_once()
        assert controller.messages[-1]['tool_steps'][0]['state'] == 'failed'
        assert 'private failure' not in str(controller.messages)
    else:
        controller.tools.execute.assert_not_called()
    assert controller.pending_approval is None


def test_auto_approval_never_answers_questions_or_changes_policy_mid_turn(controller, app):
    import json
    provider(controller, [Reply('', [ToolCall('q', 'ask_user_question', json.dumps(question()))]), Reply('收到选择。')])
    assert controller.save_settings('v4', 'high', auto_approve=True)
    assert controller.send('安排时间')
    until(app, lambda: controller.pending_question is not None)
    assert controller.busy and controller.pending_approval is None
    assert not controller.save_settings('v4', 'high', auto_approve=False)
    assert controller.settings['auto_approve'] is True
    assert controller.answer_question(controller.pending_question['id'], 'morning')
    until(app, lambda: not controller.busy)
    assert controller.messages[-1]['state'] == 'complete'


def test_api_key_save_does_not_overwrite_conversation_options(controller):
    assert controller.save_settings('v4-pro', 'max', web_search=False, auto_approve=True)
    before = controller.config.path.read_bytes()
    assert controller.save_key('offline-test-key')
    assert controller.secrets.read() == 'offline-test-key'
    assert controller.config.path.read_bytes() == before
    assert not controller.save_settings('v4', 'low', key='replaced', auto_approve='true')
    assert controller.secrets.read() == 'offline-test-key'


@pytest.mark.parametrize('finish', ['complete', 'cancelled', 'error'])
def test_diagram_tool_streams_persists_and_restores_without_executing_game(controller, app, finish):
    import json

    from zzz_od.ai.provider import ProviderError
    from zzz_od.ai.storage import ConversationStore
    payload = {'kind': 'team', 'title': '队伍分工示意', 'basis': '根据当前讨论的假设队伍', 'items': [
        {'label': '队员甲', 'detail': '先建立输出窗口。'}, {'label': '队员乙', 'detail': '在窗口中输出。'}]}
    entered = Event()
    def final(cancel, delta):
        entered.set()
        if finish == 'error':
            raise ProviderError('模拟连接中断')
        if finish == 'cancelled':
            cancel.wait(3)
            raise Cancelled()
        return Reply('点击队员查看分工。')
    provider(controller, [Reply('', [ToolCall('diagram', 'show_diagram', json.dumps(payload))]), final])
    controller.tools.execute = Mock()
    assert controller.send('讲一下这支队伍')
    until(app, lambda: entered.is_set())
    if finish == 'cancelled':
        assert controller.diagrams[0]['title'] == payload['title']
        controller.cancel()
    until(app, lambda: not controller.busy)
    controller.tools.execute.assert_not_called()
    assert controller.pending_approval is None and controller.pending_question is None
    saved = ConversationStore(controller.store.root).load(1, controller.current_conversation_id)['messages'][-1]
    assert saved['diagrams'][0]['items'] == payload['items']
    assert saved['state'] == ('error' if finish == 'error' else finish)


def test_diagram_tool_rejects_unknown_actions_and_limits_each_turn(controller, app):
    import json
    payload = {'kind': 'flow', 'title': '流程', 'basis': '演示', 'items': [
        {'label': '配置', 'detail': '核对配置'}, {'label': '运行', 'detail': '查看结果'}]}
    provider(controller, [Reply('', [ToolCall('bad', 'show_diagram', json.dumps({**payload, 'action': 'start_task'}))]),
                          Reply('', [ToolCall(str(i), 'show_diagram', json.dumps({**payload, 'title': str(i)})) for i in range(4)]),
                          Reply('已保留三张图示。')])
    assert controller.send('展示流程')
    until(app, lambda: not controller.busy)
    answer = controller.messages[-1]
    assert len(answer['diagrams']) == 3
    assert answer['tool_steps'][0]['state'] == answer['tool_steps'][-1]['state'] == 'failed'


def test_diagram_survives_shutdown_and_late_old_account_cannot_add_one(controller, app):
    import json

    from zzz_od.gui.services.chat_controller import Invocation
    payload = {'kind': 'flow', 'title': '流程', 'basis': '示意', 'items': [
        {'label': '配置', 'detail': '检查'}, {'label': '运行', 'detail': '核对'}]}
    entered = Event()
    def waiting(cancel, delta):
        entered.set()
        cancel.wait(3)
        raise Cancelled()
    provider(controller, [Reply('', [ToolCall('d', 'show_diagram', json.dumps(payload))]), waiting])
    assert controller.send('讲解')
    until(app, entered.is_set)
    old_turn = controller._turn
    controller.shutdown()
    saved = controller.store.load(1, old_turn.conversation_id)['messages'][-1]
    assert saved['state'] == 'cancelled' and len(saved['diagrams']) == 1
    late = Invocation(old_turn, 'show_diagram', payload)
    controller._on_tool(late)
    assert late.result.result()['state'] == 'cancelled'
    assert len(old_turn.diagrams) == 1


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


def question():
    return {'question': '要安排在什么时候？', 'options': [
        {'id': 'morning', 'label': '早上九点', 'description': '每天 09:00'},
        {'id': 'evening', 'label': '晚上八点', 'description': '每天 20:00'}], 'allow_custom': True}


def test_question_pauses_turn_then_resumes_with_validated_choice_and_audit(controller, app):
    import json
    answers = []
    class Fake:
        def complete(self, messages, tools, cancel, delta):
            if messages[-1]['role'] == 'user':
                assert any(item['function']['name'] == 'ask_user_question' for item in tools)
                return Reply('', [ToolCall('ask1', 'ask_user_question', json.dumps(question()))])
            answers.append(json.loads(messages[-1]['content']))
            return Reply('好，选在早上。还没有创建计划。')
    assert controller.save_settings('v4', 'high', 'offline-test-key')
    controller._provider_factory = lambda *args: Fake()
    assert controller.send('帮我安排时间')
    until(app, lambda: getattr(controller, 'pending_question', None) is not None or not controller.busy)
    pending = controller.pending_question
    assert pending and controller.busy and controller.pending_approval is None
    assert not controller.answer_question(pending['id'], 'invented', '')
    assert controller.pending_question
    assert controller.answer_question(pending['id'], 'morning', '')
    assert not controller.answer_question(pending['id'], 'evening', '')
    until(app, lambda: not controller.busy)
    assert answers[0]['choice_id'] == 'morning' and answers[0]['answer'] == '早上九点'
    assert any('早上九点' in message['content'] for message in controller.messages if message['role'] == 'system')
    assert controller.messages[-1]['state'] == 'complete'


def test_question_audit_failure_is_still_visible_after_answer_finishes(controller, app):
    import json
    provider(controller, [Reply('', [ToolCall('q', 'ask_user_question', json.dumps(question()))]), Reply('选择已收到。')])
    controller.send('先问我')
    until(app, lambda: controller.pending_question is not None)
    original = controller.store.append
    controller.store.append = Mock(side_effect=OSError('disk unavailable'))
    controller.answer_question(controller.pending_question['id'], 'morning')
    controller.store.append = original
    until(app, lambda: not controller.busy)
    assert '记录保存失败' in controller.status_text


@pytest.mark.parametrize('action', ['cancel', 'switch', 'shutdown', 'expire', 'skip'])
def test_pending_question_cannot_survive_cancel_switch_exit_or_timeout(controller, app, action):
    import json
    provider(controller, [Reply('', [ToolCall('ask1', 'ask_user_question', json.dumps(question()))]), Reply('暂时不安排。')])
    controller.send('安排一下')
    until(app, lambda: getattr(controller, 'pending_question', None) is not None or not controller.busy)
    assert controller.pending_question
    old = controller.pending_question['id']
    if action == 'switch':
        controller.ctx.current_instance_idx = 2
        controller.account_changed()
    elif action == 'expire':
        from unittest.mock import patch
        with patch('zzz_od.gui.services.chat_controller.time.monotonic', return_value=time.monotonic() + 601):
            controller._expire_approval()
    elif action == 'skip':
        controller.skip_question(old)
    else:
        getattr(controller, action)()
    assert controller.pending_question is None
    assert not controller.answer_question(old, 'morning', '')
    until(app, lambda: not controller.busy)


def test_web_setting_controls_registration_and_sources_survive_restart(controller, app):
    from unittest.mock import Mock
    source = {'id': 'web1', 'url': 'https://example.com/news', 'title': '公告',
              'published_at': None, 'retrieved_at': '2026-12-04T12:00:00+08:00'}
    seen = []
    class Fake:
        def complete(self, messages, tools, cancel, delta):
            seen.append([item['function']['name'] for item in tools])
            if messages[-1]['role'] == 'user' and 'web_search' in seen[-1]:
                return Reply('', [ToolCall('web1', 'web_search', '{"query":"绝区零 公告"}')])
            return Reply('查看公告 [web1]')
    controller._provider_factory = lambda *args: Fake()
    controller._web_factory = Mock(return_value=SimpleNamespace(sources=[source], execute=Mock(return_value={'ok': True})))
    controller.save_settings('v4', 'high', 'offline-test-key', web_search=True)
    controller.send('最新公告')
    until(app, lambda: not controller.busy)
    assert 'web_search' in seen[0] and controller.sources == [source]
    restored = ChatController(controller.ctx, SimpleNamespace(), root=controller.root)
    try:
        assert restored.sources == [source]
    finally:
        restored.shutdown()
    controller.save_settings('v4', 'high', web_search=False)
    controller.send('再聊聊')
    until(app, lambda: not controller.busy)
    assert 'web_search' not in seen[-1] and controller.sources == []
    assert controller._web_factory.call_count == 1


def test_selected_answer_does_not_bypass_separate_game_confirmation(controller, app):
    import json
    provider(controller, [Reply('', [ToolCall('q', 'ask_user_question', json.dumps(question()))]),
                          Reply('', [ToolCall('w', 'start_task', '{"app_id":"daily"}')]), Reply('没有执行。')])
    controller.tools.prepare = Mock(return_value=ToolRequest('start_task', {}, 1, '启动日常', '当前账号'))
    controller.tools.execute = Mock()
    controller.send('问我再决定')
    until(app, lambda: controller.pending_question is not None)
    controller.answer_question(controller.pending_question['id'], 'morning')
    until(app, lambda: controller.pending_approval is not None)
    controller.tools.execute.assert_not_called()
    controller.approve(controller.pending_approval['id'], False)
    until(app, lambda: not controller.busy)
    controller.tools.execute.assert_not_called()


def test_tool_round_stream_is_replaced_and_cancellation_still_unblocks(controller, app):
    waiting = Event()
    def final(cancel, delta):
        delta('本轮新正文')
        waiting.set()
        cancel.wait(3)
        raise Cancelled()
    provider(controller, [Reply('先去查查', [ToolCall('r', 'get_account_state', '{}')]), final])
    controller.tools.read = Mock(return_value={'ok': True})
    controller.send('看看任务')
    until(app, lambda: waiting.is_set() and '本轮新正文' in controller.streaming_text)
    assert controller.streaming_text == '本轮新正文'
    assert controller.tool_steps[0]['commentary'] == '先去查查'
    controller.cancel()
    until(app, lambda: not controller.busy)
    assert controller.messages[-2 if controller.messages[-1]['role'] == 'system' else -1]['tool_steps'][0]['commentary'] == '先去查查'


def test_invalid_question_is_returned_as_error_without_showing_a_card(controller, app):
    provider(controller, [Reply('', [ToolCall('q', 'ask_user_question', '{"question":"x","options":[]}')]), Reply('我重新说明一下。')])
    controller.send('问我')
    until(app, lambda: not controller.busy)
    assert controller.pending_question is None
    assert controller.messages[-1]['state'] == 'complete'


@pytest.mark.parametrize('decision', ['accept', 'decline', 'revoke', 'switch'])
def test_permanent_delete_requires_its_own_live_confirmation(controller, app, tmp_path, monkeypatch, decision):
    import json
    from pathlib import Path

    from zzz_od.ai.desktop_access import DesktopAccess
    from zzz_od.gui.widgets.chat_permissions_dialog import ChatPermissionsDialog

    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    directory = tmp_path / 'allowed'
    directory.mkdir()
    target = directory / 'report.txt'
    target.write_text('private data')
    access = controller.desktop_access = DesktopAccess(tmp_path / 'settings', tmp_path / 'program')
    panel = ChatPermissionsDialog(controller, None)
    panel._show(directory, False, None)
    panel.boxes['delete'].setChecked(True)
    panel.automatic.setChecked(True)
    panel.save()
    rule, = access.snapshot(1)
    args = json.dumps({'resource': rule.key, 'path': 'report.txt'})
    provider(controller, [Reply('', [ToolCall('call1', 'desktop_delete', args),
                                     ToolCall('call2', 'desktop_delete', args)]), Reply('知道了。')])
    assert controller.save_settings('v4', 'high', auto_approve=True)
    assert controller.send('删除报告')
    until(app, lambda: controller.pending_approval is not None)
    request = controller.pending_approval
    assert '永久删除' in request['confirm_text'] and str(target) in request['details']
    assert target.exists()
    if decision == 'revoke':
        access.clear(1)
    if decision == 'switch':
        controller.ctx.current_instance_idx = 2
        controller.account_changed()
    controller.approve(request['id'], decision != 'decline')
    until(app, lambda: not controller.busy)
    assert target.exists() == (decision != 'accept')
    if decision in ('accept', 'decline'):
        controller.new_conversation()
        assert not access.snapshot(1)


def test_file_content_is_available_for_one_turn_only(controller, app, tmp_path, monkeypatch):
    import json
    from pathlib import Path

    from zzz_od.ai.desktop_access import DesktopAccess

    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    folder = tmp_path / 'workspace'
    folder.mkdir()
    (folder / '隐私测试.txt').write_text('本轮工具正文', encoding='utf-8')
    access = controller.desktop_access = DesktopAccess(tmp_path / 'config', tmp_path / 'install')
    rule = access.grant(folder, ('read',), automatic=True)
    access.save(1, (), (rule,))
    seen = []

    class Fake:
        def complete(self, messages, tools, cancel, delta):
            names = {t['function']['name'] for t in tools}
            seen.append((json.dumps(messages, ensure_ascii=False), names))
            if len(seen) == 1:
                return Reply('', [ToolCall('read', 'desktop_read', json.dumps(
                    {'resource': rule.key, 'path': '隐私测试.txt'}, ensure_ascii=False))])
            return Reply('已处理。')

    controller._provider_factory = lambda *args: Fake()
    assert controller.save_settings('v4', 'high', 'offline-test-key')
    assert controller.send('读取目录下的文本')
    until(app, lambda: not controller.busy)
    assert 'desktop_read' in seen[0][1] and 'desktop_delete' not in seen[0][1]
    assert '本轮工具正文' in seen[1][0]
    assert str(folder) not in seen[1][0]
    access.clear(1)
    assert controller.send('现在还有文件权限吗？')
    until(app, lambda: not controller.busy)
    assert not any(n.startswith('desktop_') for n in seen[2][1])
    assert '隐私测试.txt' not in seen[2][0] and '本轮工具正文' not in seen[2][0]
