"""离线走完原生对话、授权与运行回执。运行入口由测试 Future 替代。"""
from __future__ import annotations

import json
import time
from concurrent.futures import Future
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult,
    RunFinishReason,
    TaskOutcome,
)
from one_dragon.base.operation.application.execution_history import ExecutionHistory
from one_dragon.base.operation.operation_base import OperationResult
from zzz_od.ai.provider import Reply, ToolCall
from zzz_od.ai.task_receipt import make_receipt, receipt_text
from zzz_od.gui.services.chat_controller import ChatController


def until(predicate) -> None:
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return
        QTest.qWait(5)
    assert predicate()


@pytest.fixture
def host(tmp_path: Path):
    app = QApplication.instance() or QApplication([])
    future = Future()
    run = SimpleNamespace(
        is_busy=False, stop_generation=0, is_app_registered=lambda _: True,
        is_app_standalone_available=lambda _: True,
        get_application_issues=Mock(return_value=[]), get_group_issues=Mock(return_value=[]),
        get_application_name=lambda app_id: {'one_dragon': '每日任务', 'coffee': '咖啡店', 'power': '体力计划'}[app_id],
        submit_application=Mock(return_value=future), submission_progress=Mock(return_value=None),
    )
    ctx = SimpleNamespace(current_instance_idx=1, ready_for_application=True, run_context=run,
                          app_group_manager=SimpleNamespace(get_one_dragon_group_config=lambda idx: SimpleNamespace(
                              app_list=[SimpleNamespace(app_id=app, enabled=True) for app in ('coffee', 'power')])),
                          one_dragon_config=SimpleNamespace(instance_list=[SimpleNamespace(idx=1, name='演示账号')]))
    model = Mock()
    model.complete.side_effect = [Reply('', [ToolCall('launch', 'start_task', '{"app_id":"one_dragon"}')]),
                                  Reply('已提交，等任务结果吧。')]
    controller = ChatController(ctx, SimpleNamespace(), root=tmp_path, provider_factory=lambda *_: model)
    assert controller.save_settings('v4', 'high', 'test-key', web_search=False, auto_approve=True)
    yield SimpleNamespace(c=controller, ctx=ctx, run=run, future=future, provider=model)
    controller.shutdown()
    app.processEvents()


def launch(host) -> str:
    c = host.c
    assert c.send('执行我的日常')
    until(lambda: not c.busy)
    assert c.messages[1]['role'] == 'system'
    receipt = c.messages[1]['task_receipt']
    assert receipt['state'] == 'accepted' and receipt['automatic']
    return c.current_conversation_id


def finish(host) -> None:
    host.future.set_result(ApplicationRunResult(
        RunFinishReason.COMPLETED, 'one_dragon', 1, 'one_dragon', run_id='r1', report_id='report1',
        operation_result=OperationResult(True),
        task_results=(TaskOutcome('coffee', 1, 'one_dragon', 'succeeded', '已领取'),
                      TaskOutcome('power', 1, 'one_dragon', 'skipped', '尚未添加体力计划'))))
    host.c.task_tracker.poll()


def test_accept_progress_and_final_patch_one_record_no_model_replay(host):
    identity = launch(host)
    c = host.c
    initial = c.store.load(1, identity)
    host.run.submission_progress.return_value = {
        'instance_idx': 1, 'phase': 'PAUSED', 'report_id': 'report1',
        'tasks': [{'app_id': 'coffee', 'instance_idx': 1, 'state': 'running', 'status': ''}]}
    c.task_tracker.poll()
    assert c.messages[1]['task_receipt']['phase'] == 'PAUSED'
    assert c.messages[1]['task_receipt']['tasks'][0]['name'] == '咖啡店'
    finish(host)
    saved = c.store.load(1, identity)
    assert len(c.messages) == 3 and saved['messages'] == c.messages
    assert saved['updated_at'] == initial['updated_at']
    assert saved['protocol_turns'] == initial['protocol_turns']
    assert c.messages[1]['task_receipt']['state'] == 'partial'
    assert '尚未添加体力计划' in c.messages[1]['content']
    assert c.messages[-1] == initial['messages'][-1]
    c.reload()
    assert c.messages == saved['messages']
    host.run.submit_application.assert_called_once()
    assert host.provider.complete.call_count == 2


def test_manual_confirmation_displays_missing_tasks_and_accepts_only_once(host):
    host.run.get_group_issues.return_value = [ApplicationIssue('missing_plan', '没有选择副本', 'power')]
    c = host.c
    assert c.save_settings('v4', 'high', 'test-key', web_search=False, auto_approve=False)
    assert c.send('执行日常')
    until(lambda: c.pending_approval is not None)
    request = c.pending_approval
    assert '体力计划' in request['details'] and '没有选择副本' in request['details']
    assert '跳过' in request['confirm_text']
    host.run.submit_application.assert_not_called()
    c.approve(request['id'], True)
    c.approve(request['id'], True)
    until(lambda: not c.busy)
    finish(host)
    assert c.messages[1]['task_receipt']['state'] == 'partial'
    assert not c.messages[1]['task_receipt']['automatic']
    host.run.submit_application.assert_called_once()


@pytest.mark.parametrize('change', ['account', 'conversation', 'deleted', 'account_deleted', 'shutdown'])
def test_late_finish_does_not_hijack_ui_or_recreate_removed_history(host, change):
    c = host.c
    identity = launch(host)
    if change == 'account':
        host.ctx.current_instance_idx = 2
        c.account_changed()
    elif change == 'conversation':
        c.new_conversation()
    elif change == 'deleted':
        c.delete_conversation()
    elif change == 'account_deleted':
        assert c.remove_account_data(1)
    else:
        c.shutdown()
    before = c.current_conversation_id
    finish(host)
    assert c.current_conversation_id == before
    if change in {'deleted', 'account_deleted'}:
        assert not c.store.list(1)
    elif change == 'shutdown':
        restored = ChatController(host.ctx, SimpleNamespace(), root=c.root)
        assert restored.messages[1]['task_receipt']['state'] == 'unknown'
        restored.shutdown()
    else:
        assert not c.messages
        assert c.store.load(1, identity)['messages'][1]['task_receipt']['state'] == 'partial'
    host.run.submit_application.assert_called_once()


@pytest.mark.parametrize('cancelled', [True, False])
def test_cancelled_or_exception_stays_visible_without_raw_exception(host, cancelled):
    launch(host)
    if cancelled:
        host.future.cancel()
    else:
        host.future.set_exception(RuntimeError('VERY_PRIVATE'))
    until(lambda: host.c.messages[1]['task_receipt']['state'] not in {'accepted', 'running'})
    item = host.c.messages[1]
    assert item['task_receipt']['state'] == ('cancelled' if cancelled else 'failed')
    assert 'VERY_PRIVATE' not in str(item)


def test_result_before_model_finishes_survives_cancel(host):
    waiting = Event()

    def final(messages, tools, cancel, delta):
        if messages[-1]['role'] == 'user':
            return Reply('', [ToolCall('launch', 'start_task', '{"app_id":"one_dragon"}')])
        waiting.set()
        cancel.wait(3)
        return Reply('结果在这里')

    host.provider.complete.side_effect = final
    assert host.c.send('执行日常')
    until(waiting.is_set)
    try:
        finish(host)
        assert host.c.messages[1]['task_receipt']['state'] == 'partial'
    finally:
        host.c.cancel()
    until(lambda: not host.c.busy)
    assert host.c.messages[1]['task_receipt']['state'] == 'partial'
    host.run.submit_application.assert_called_once()


def test_restart_recovers_only_exact_local_report_and_account(host):
    identity = launch(host)
    host.run.submission_progress.return_value = {
        'instance_idx': 1, 'phase': 'RUNNING', 'report_id': 'match', 'tasks': []}
    host.c.shutdown()
    history = Mock()
    history.cached_snapshot.return_value = [
        {'id': 'unrelated', 'instance_idx': 1, 'state': 'completed'},
        {'id': 'match', 'instance_idx': 2, 'state': 'completed'},
        {'id': 'match', 'instance_idx': 1, 'state': 'interrupted', 'status': '上次退出', 'tasks': []}]
    host.ctx.execution_history = history
    restored = ChatController(host.ctx, SimpleNamespace(), root=host.c.root)
    try:
        assert restored.current_conversation_id == identity
        assert restored.messages[1]['task_receipt']['state'] == 'interrupted'
        assert '上次退出' in restored.messages[1]['content']
        host.run.submit_application.assert_called_once()
    finally:
        restored.shutdown()


def test_failed_final_write_leaves_visible_result_and_no_second_submission(host):
    launch(host)
    host.c.store.update_task_receipt = Mock(side_effect=OSError('VERY_PRIVATE'))
    finish(host)
    assert host.c.messages[1]['task_receipt']['state'] == 'partial'
    assert host.c.status_is_error and '保存' in host.c.status_text and 'VERY_PRIVATE' not in host.c.status_text
    host.run.submit_application.assert_called_once()


def test_storage_rejects_forged_terminal_and_preserves_existing_messages(host):
    c = host.c
    identity = c.store.create(1)['id']
    accepted = make_receipt('a' * 32, '每日任务', False, {'state': 'accepted'})
    with pytest.raises(ValueError):
        c.store.append(1, identity, 'assistant', '已完成', task_receipt=accepted)
    c.store.append(1, identity, 'system', receipt_text(accepted), task_receipt=accepted)
    with pytest.raises(ValueError):
        c.store.update_task_receipt(1, identity, {**accepted, 'action': 'start_task'})
    assert not c.store.update_task_receipt(1, identity, {**accepted, 'title': '另一个任务'})
    completed = {**accepted, 'state': 'stopped'}
    assert c.store.update_task_receipt(1, identity, completed)
    assert not c.store.update_task_receipt(1, identity, accepted)
    assert c.store.load(1, identity)['messages'][0]['task_receipt'] == completed


@pytest.fixture
def followup(host, tmp_path: Path):
    """使用真实历史存储、真实聊天协议和受控执行器，刻意混入另一个账号的同名项。"""
    c = host.c
    host.ctx.app_group_manager.get_group_list = Mock(return_value=['one_dragon', 'special'])
    host.run.get_run_record = Mock(return_value=None)
    history = ExecutionHistory(tmp_path / 'runs.json')
    host.ctx.execution_history = history
    identity = launch(host)
    report_id = history.begin('one_dragon', 1, 'one_dragon')
    rows = (TaskOutcome('coffee', 1, 'one_dragon', 'succeeded', '已领取'),
            TaskOutcome('power', 2, 'special', 'failed', '其他账号的原因'),
            TaskOutcome('power', 1, 'special', 'skipped', '还没有体力计划'))
    for row in rows:
        history.task(report_id, row.app_id, row.instance_idx, row.group_id, row.state, row.status)
    history.finish(report_id, 'completed', '其他账号的原因')
    host.future.set_result(ApplicationRunResult(
        RunFinishReason.COMPLETED, 'one_dragon', 1, 'one_dragon', run_id='r1', report_id=report_id,
        operation_result=OperationResult(True), task_results=rows))
    c.task_tracker.poll()
    host.request_id = c.messages[1]['task_receipt']['request_id']
    host.report_id = report_id
    host.chat_id = f'1:{identity}'
    host.history = history
    host.retry = Future()
    host.run.submit_application.reset_mock()
    host.run.submit_application.return_value = host.retry
    host.provider.complete.reset_mock()
    return host


def test_model_followup_checks_latest_receipt_and_current_blocker_without_running(followup):
    h = followup
    h.run.get_application_issues.return_value = [ApplicationIssue('missing_plan', '请选择副本和次数', 'power')]
    h.provider.complete.side_effect = [
        Reply('', [ToolCall('check', 'get_task_followup', '{}')]), Reply('先补一下体力计划。')]
    assert h.c.send('为什么刚才没跑完？')
    until(lambda: not h.c.busy)
    before, after = h.provider.complete.call_args_list
    assert h.request_id in before.args[0][0]['content']
    result = json.loads(next(m['content'] for m in reversed(after.args[0]) if m['role'] == 'tool'))
    assert result['state'] == 'partial' and result['request_id'] == h.request_id
    assert '其他账号' not in str(result) and result['attention_count'] == 1
    assert result['tasks'][0]['name'] == '咖啡店' and 'target_id' not in result['tasks'][0]
    row = result['tasks'][1]
    assert row['status'] == '还没有体力计划' and '请选择副本' in row['current_reason']
    assert row['actions'] == ['open_task_settings']
    h.run.submit_application.assert_not_called()


def test_model_retry_uses_only_bound_row_once_and_keeps_previous_receipt(followup):
    h = followup
    calls = []

    def provider(messages, tools, cancel, delta):
        if messages[-1]['role'] == 'user':
            return Reply('', [ToolCall('a', 'get_task_followup', '{}')])
        result = json.loads(messages[-1]['content'])
        calls.append(result)
        if len(calls) == 1:
            params = json.dumps({'target_id': result['tasks'][1]['target_id']})
            return Reply('', [ToolCall('b', 'retry_task_item', params), ToolCall('c', 'retry_task_item', params)])
        return Reply('已经提交重试。')

    h.provider.complete.side_effect = provider
    assert h.c.send('只重试刚才跳过的体力计划')
    until(lambda: not h.c.busy)
    h.run.submit_application.assert_called_once_with('power', 1, 'special', single_instance=True, expected_stop_generation=0)
    assert calls[-1]['state'] == 'accepted'
    receipts = [m['task_receipt'] for m in h.c.messages if 'task_receipt' in m]
    assert len(receipts) == 2 and receipts[0]['state'] == 'partial'
    assert receipts[1]['state'] == 'accepted' and receipts[1]['automatic']
    h.retry.set_result(ApplicationRunResult(RunFinishReason.FAILED, 'power', 1, 'special',
                                             status='暂时没找到画面', report_id='retry'))
    h.c.task_tracker.poll()
    h.c.reload()
    assert h.c.messages[-2]['task_receipt']['state'] == 'failed'
    assert h.c.messages[1]['task_receipt'] == receipts[0]
    assert h.provider.complete.call_count == 3


def test_direct_retry_does_not_call_model_and_needs_confirmation_even_without_key(followup):
    h = followup
    c = h.c
    assert c.save_settings('v4', 'high', auto_approve=False)
    assert c.delete_key()
    assert c.request_task_action(h.chat_id, h.request_id, 1, 'retry_task_item')
    pending = c.pending_approval
    assert '体力计划' in pending['title'] and '还没有体力计划' in pending['details']
    assert not c.request_task_action(h.chat_id, h.request_id, 1, 'retry_task_item')
    h.run.submit_application.assert_not_called()
    c.approve(pending['id'], True)
    c.approve(pending['id'], True)
    assert not c.busy and c.pending_approval is None
    h.run.submit_application.assert_called_once_with('power', 1, 'special', single_instance=True, expected_stop_generation=0)
    assert c.messages[-1]['task_receipt']['state'] == 'accepted'
    assert not c.messages[-1]['task_receipt']['automatic']
    assert not c.request_task_action(h.chat_id, h.request_id, 1, 'retry_task_item')
    h.run.submit_application.assert_called_once()
    h.provider.complete.assert_not_called()


@pytest.mark.parametrize('change', ['stop', 'busy', 'account', 'config', 'expired', 'cancel', 'denied', 'timeout', 'newer'])
def test_direct_retry_rechecks_all_conditions_after_confirmation(followup, change):
    h = followup
    c = h.c
    assert c.save_settings('v4', 'high', auto_approve=False)
    assert c.request_task_action(h.chat_id, h.request_id, 1, 'retry_task_item')
    pending = c.pending_approval
    if change == 'stop':
        h.run.stop_generation += 1
    elif change == 'busy':
        h.run.is_busy = True
    elif change == 'account':
        h.ctx.current_instance_idx = 2
        c.account_changed()
    elif change == 'config':
        h.run.get_application_issues.return_value = [ApplicationIssue('missing_plan', '缺少体力计划', 'power')]
    elif change == 'expired':
        h.history.path.unlink()
    elif change == 'cancel':
        c.cancel()
    elif change == 'timeout':
        c._pending = (*c._pending[:3], 0)
        c._expire_approval()
    elif change == 'newer':
        newer = h.history.begin('power', 1, 'special')
        h.history.task(newer, 'power', 1, 'special', 'succeeded', '已完成')
        h.history.finish(newer, 'completed', '已完成')
    c.approve(pending['id'], change != 'denied')
    assert not c.busy and not c.pending_approval
    h.run.submit_application.assert_not_called()
    h.provider.complete.assert_not_called()


def test_config_navigation_rechecks_exact_issue_and_never_executes(followup):
    h = followup
    issue = ApplicationIssue('missing_model', '缺少战斗模型', 'power', 'resource_management_interface')
    h.run.get_application_issues.return_value = [issue]
    h.c.task_actions.open_settings = Mock(return_value=True)
    assert h.c.request_task_action(h.chat_id, h.request_id, 1, 'open_task_settings')
    h.c.task_actions.open_settings.assert_called_once_with(issue)
    assert not h.c.request_task_action(h.chat_id, h.request_id, 1, 'retry_task_item')
    assert '缺少战斗模型' in h.c.status_text
    h.provider.complete.assert_not_called()
    h.run.submit_application.assert_not_called()


def test_unsafe_or_stale_button_never_runs(followup):
    h = followup
    for identity, request, index in (
        (h.chat_id, h.request_id, 0), (h.chat_id, h.request_id, -1), (h.chat_id, h.request_id, True),
        (h.chat_id, 'b' * 32, 1), ('1:wrong', h.request_id, 1),
    ):
        assert not h.c.request_task_action(identity, request, index, 'retry_task_item')
    h.c.messages[1]['task_receipt']['tasks'][1]['name'] = '咖啡店'
    assert not h.c.request_task_action(h.chat_id, h.request_id, 1, 'retry_task_item')
    h.c.new_conversation()
    assert not h.c.request_task_action(h.chat_id, h.request_id, 1, 'retry_task_item')
    h.run.submit_application.assert_not_called()


def test_forged_task_target_cannot_run_even_when_auto_approval_is_enabled(followup):
    h = followup
    h.provider.complete.side_effect = [
        Reply('', [ToolCall('r', 'retry_task_item', '{"target_id":"fake"}')]), Reply('这项需要先核实。')]
    assert h.c.send('只重试刚才那一项')
    until(lambda: not h.c.busy)
    result = json.loads(next(m['content'] for m in reversed(h.provider.complete.call_args_list[-1].args[0]) if m['role'] == 'tool'))
    assert result['ok'] is False and '重新' in result['error']
    h.run.submit_application.assert_not_called()


def test_followup_after_restart_and_explicit_latest_run_are_separate(followup):
    h = followup
    c = h.c
    c.tools.forget_account(1)
    c.reload()
    h.provider.complete.side_effect = [
        Reply('', [ToolCall('lookup', 'get_run_result', json.dumps({'request_id': h.request_id}))]),
        Reply('咖啡已买，体力计划被跳过了。')]
    assert c.send('上次安排的任务结果怎么样？')
    until(lambda: not c.busy)
    context = h.provider.complete.call_args_list[-1].args[0]
    result = json.loads(next(m['content'] for m in reversed(context) if m['role'] == 'tool'))
    assert result['state'] == 'partial' and result['request_id'] == h.request_id
    c.new_conversation()
    other = h.history.begin('power', 2, 'special')
    h.history.task(other, 'power', 2, 'special', 'failed', '其他账号的原因')
    h.history.finish(other, 'failed', '其他账号的原因')
    with pytest.raises(ValueError, match='本会话'):
        c.task_actions.query(c.messages, 1, {}, {})
    with pytest.raises(ValueError, match='不能指定'):
        c.task_actions.query(c.messages, 1, {'source': 'latest_run', 'request_id': h.request_id}, {})
    latest = c.task_actions.query(c.messages, 1, {'source': 'latest_run'}, {})
    assert latest['total'] == 2 and latest['state'] == 'partial'
    assert '其他账号' not in str(latest) and latest['tasks'][1]['actions'] == ['retry_task_item']
    h.run.submit_application.assert_not_called()


def test_followup_running_is_read_only_and_scoped_to_its_future(host):
    launch(host)
    host.run.submission_progress.return_value = {
        'instance_idx': 1, 'phase': 'PAUSED', 'report_id': 'active',
        'tasks': [{'app_id': 'power', 'instance_idx': 1, 'state': 'skipped', 'status': '缺少计划'},
                  {'app_id': 'coffee', 'instance_idx': 2, 'state': 'running', 'status': '其他账号'}]}
    host.c.task_tracker.poll()
    targets = {}
    result = host.c.task_actions.query(host.c.messages, 1, {}, targets)
    assert result['state'] == 'running' and result['phase'] == 'PAUSED'
    assert len(result['tasks']) == 1 and not result['tasks'][0]['actions']
    assert not targets and '其他账号' not in str(result)


def test_damaged_history_stays_read_only_and_never_leaks_sensitive_details(followup):
    h = followup
    h.history.path.write_text('broken', encoding='utf-8')
    h.c.messages[1]['task_receipt']['tasks'][1]['status'] = 'C:/private/secret-file'
    targets = {}
    result = h.c.task_actions.query(h.c.messages, 1, {}, targets)
    assert 'warning' in result and 'secret-file' not in str(result) and not targets
    assert not h.c.request_task_action(h.chat_id, h.request_id, 1, 'retry_task_item')
    h.run.submit_application.assert_not_called()
    assert h.history.path.read_text(encoding='utf-8') == 'broken'


def test_target_grants_only_advertised_action_and_expires_with_turn(followup):
    h = followup
    h.run.get_application_issues.return_value = [ApplicationIssue('missing_plan', '先选次数', 'power')]
    targets = {}
    result = h.c.task_actions.query(h.c.messages, 1, {}, targets)
    args = {'target_id': result['tasks'][1]['target_id']}
    h.run.get_application_issues.return_value = []
    with pytest.raises(ValueError, match='重新'):
        h.c.task_actions.from_tool(1, 'retry_task_item', args, targets)
    with pytest.raises(ValueError, match='重新'):
        h.c.task_actions.from_tool(1, 'open_task_settings', args, {})
    with pytest.raises(ValueError, match='未知字段'):
        h.c.task_actions.from_tool(1, 'open_task_settings', {**args, 'app_id': 'coffee'}, targets)
    h.run.submit_application.assert_not_called()


def test_model_cannot_fall_back_to_daily_start_after_declined_retry(followup):
    h = followup
    assert h.c.save_settings('v4', 'high', auto_approve=False)

    def provider(messages, *_):
        if messages[-1]['role'] == 'user':
            return Reply('', [ToolCall('first', 'get_task_followup', '{}')])
        result = json.loads(messages[-1]['content'])
        if 'tasks' in result:
            args = {'target_id': result['tasks'][1]['target_id']}
            return Reply('', [ToolCall('retry', 'retry_task_item', json.dumps(args))])
        if result.get('state') == 'declined':
            return Reply('', [ToolCall('fallback', 'start_task', '{"app_id":"one_dragon"}')])
        return Reply('这次没有执行。')

    h.provider.complete.side_effect = provider
    assert h.c.send('只重试体力计划')
    until(lambda: h.c.pending_approval)
    h.c.approve(h.c.pending_approval['id'], False)
    until(lambda: not h.c.busy or h.c.pending_approval)
    assert not h.c.pending_approval and not h.c.busy
    h.run.submit_application.assert_not_called()


def test_local_retry_declined_by_executor_preserves_original_and_releases_controls(followup):
    h = followup
    h.run.submit_application.return_value = None
    assert not h.c.request_task_action(h.chat_id, h.request_id, 1, 'retry_task_item')
    assert not h.c.busy and h.c.pending_approval is None
    assert h.c.status_is_error and '未被' in h.c.status_text
    assert len(h.c.messages) == 3 and h.c.messages[1]['task_receipt']['state'] == 'partial'
    h.run.submit_application.assert_called_once()
    h.provider.complete.assert_not_called()
