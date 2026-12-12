"""离线走完原生对话、授权与运行回执。运行入口由测试 Future 替代。"""
from __future__ import annotations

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
