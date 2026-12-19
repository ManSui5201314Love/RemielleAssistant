"""AI 工具的参数、确认身份、真实运行结果和隐私边界。"""
from concurrent.futures import Future
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from one_dragon.base.config.schedule_config import ScheduleTask
from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult,
    RunFinishReason,
    TaskOutcome,
)
from one_dragon.base.operation.operation_base import OperationResult
from zzz_od.ai.game_tools import GameTools


@pytest.fixture
def tools():
    run = SimpleNamespace(
        is_busy=False, stop_generation=2, standalone_apps=['daily'],
        is_app_registered=lambda app: app in {'daily', 'one_dragon'},
        is_app_standalone_available=lambda app: app == 'daily',
        get_application_name=lambda app: {'daily': '每日', 'one_dragon': '每日流程'}[app],
        get_run_record=lambda app, idx: None,
        get_application_issues=Mock(return_value=[]), get_group_issues=Mock(return_value=[]),
        execution_snapshot=lambda: {'run_id': 'r1', 'instance_idx': 1, 'busy': True, 'phase': 'RUNNING'},
        submit_application=Mock(return_value=Future()), control_execution=Mock(return_value=True),
    )
    ctx = SimpleNamespace(current_instance_idx=1, ready_for_application=True, run_context=run,
                          get_application_issues=run.get_application_issues,
                          one_dragon_config=SimpleNamespace(instance_list=[SimpleNamespace(idx=1, name='测试账号')]),
                          app_group_manager=SimpleNamespace(get_one_dragon_group_config=lambda idx: SimpleNamespace(
                              app_list=[SimpleNamespace(app_id='daily', enabled=True)])),
                          execution_history=SimpleNamespace(snapshot=lambda: [], error=''),
                          secret_cookie='never-expose-me')
    schedules = SimpleNamespace(service=SimpleNamespace(tasks=[], next_run=lambda task, now: None),
                                upsert=Mock(return_value=True), remove=Mock(return_value=True))
    return GameTools(ctx, schedules)


def test_read_snapshot_is_allowlisted_and_estimate_is_not_live(tools):
    value = tools.read('get_account_state', {}, 1)
    assert value['account'] == {'index': 1, 'name': '测试账号'}
    assert value['energy']['estimated'] is None
    assert '估算' in value['energy']['source']
    assert 'never-expose-me' not in str(value)
    assert len(value['applications']) == 2


def test_daily_context_uses_enabled_tasks_and_shared_preparation(tools):
    tools.ctx.app_group_manager.get_one_dragon_group_config = lambda account: SimpleNamespace(
        app_list=[SimpleNamespace(app_id='daily', enabled=True)])
    tools.ctx.get_application_issues = Mock(return_value=[ApplicationIssue('missing_plan', '请添加计划', 'daily')])
    result = tools.read('get_account_state', {'section': 'daily'}, 1)
    task = result['sections']['tasks']['data'][0]
    assert task['id'] == 'daily' and task['preparation']['ok'] is False
    assert task['preparation']['issues'][0]['message'] == '请添加计划'
    tools.ctx.get_application_issues.assert_called_once_with('daily', 1, 'one_dragon')
    assert result['sections']['history']['data'] == []
    assert result['record_status_meaning']['1'] == '已完成'
    assert 'never-expose-me' not in str(result)
    tools.ctx.run_context.submit_application.assert_not_called()


def test_daily_context_keeps_other_sections_when_history_fails(tools):
    tools.ctx.execution_history.snapshot = Mock(side_effect=OSError('private path'))
    result = tools.read('get_account_state', {'section': 'daily'}, 1)
    assert result['ok'] and result['partial']
    assert result['sections']['history']['ok'] is False
    assert result['sections']['tasks']['ok'] and result['sections']['schedules']['ok']
    assert 'private path' not in str(result)


def test_daily_summary_keeps_missing_notes_unknown_and_does_not_mutate_sources(tools):
    local = tools.read('get_account_state', {'section': 'daily'}, 1)
    result = tools.with_daily_notes(local, {'ok': False, 'state': 'not_logged_in', 'error': '请扫码'})
    assert result['ok'] and result['partial']
    assert result['sections']['miyoushe']['ok'] is False
    assert 'energy' not in result['sections']['miyoushe']
    assert 'miyoushe' not in local['sections']


def test_daily_summary_filters_notes_and_retains_timestamp_and_unknown_values(tools):
    local = tools.read('get_account_state', {'section': 'daily'}, 1)
    notes = {'ok': True, 'cached': True, 'source': '米游社便笺', 'observed_at': '2026-12-10T12:00:00+08:00',
             'energy': {'current': 180, 'maximum': 240}, 'scratch_card': 'unknown',
             'role': {'nickname': '柚子控', 'level': 60, 'uid': 'private-uid'}, 'cookie': 'never-expose-me'}
    result = tools.with_daily_notes(local, notes)
    snapshot = result['sections']['miyoushe']
    assert snapshot['observed_at'] == notes['observed_at'] and snapshot['cached'] is True
    assert snapshot['scratch_card'] == 'unknown' and snapshot['energy']['current'] == 180
    assert snapshot['role']['nickname'] == '柚子控'
    assert 'never-expose-me' not in str(result) and 'private-uid' not in str(result)
    notes['energy']['current'] = 0
    assert snapshot['energy']['current'] == 180


def test_daily_context_rejects_another_account_and_keeps_config_failures_explicit(tools):
    tools.ctx.current_instance_idx = 2
    with pytest.raises(ValueError, match='账号'):
        tools.read('get_account_state', {'section': 'daily'}, 1)
    tools.ctx.current_instance_idx = 1
    tools.ctx.app_group_manager.get_one_dragon_group_config = Mock(side_effect=ValueError('坏配置'))
    result = tools.read('get_account_state', {'section': 'daily'}, 1)
    assert result['sections']['tasks']['ok'] is False and result['partial']
    assert result['sections']['history']['ok']


@pytest.mark.parametrize('name,args', [
    ('execute_shell', {'command': 'whoami'}),
    ('start_task', {'app_id': 'daily', 'instance_idx': 2}),
    ('save_schedule', {'name': '计划', 'app_id': 'daily', 'time': '25:00'}),
    ('save_schedule', {'name': '计划', 'app_id': 'daily', 'time': '12:00', 'enabled': 1}),
    ('save_schedule', {'name': '计划', 'app_id': 'daily', 'time': '12:00', 'weekdays': [True]}),
    ('start_task', {'app_id': 'private-internal-task'}),
])
def test_invalid_or_foreign_parameters_never_reach_business(tools, name, args):
    with pytest.raises(ValueError):
        tools.prepare(name, args, 1)
    tools.ctx.run_context.submit_application.assert_not_called()
    tools.schedules.upsert.assert_not_called()


def test_preparing_does_not_start_and_accepted_is_not_completed(tools):
    request = tools.prepare('start_task', {'app_id': 'daily'}, 1)
    tools.ctx.run_context.submit_application.assert_not_called()
    result = tools.execute(request)
    assert result['state'] == 'accepted'
    tools.ctx.run_context.submit_application.assert_called_once_with(
        'daily', 1, 'one_dragon', single_instance=True, expected_stop_generation=2)
    assert tools.read('get_run_result', {'request_id': result['request_id']}, 1)['state'] == 'running'
    future = tools.ctx.run_context.submit_application.return_value
    future.set_result(ApplicationRunResult(RunFinishReason.FAILED, 'daily', 1, 'one_dragon',
                                          operation_result=OperationResult(False, '失败')))
    final = tools.read('get_run_result', {'request_id': result['request_id']}, 1)
    assert final['state'] == 'failed' and not final['success']
    assert final['status'] == '失败'


def test_missing_standalone_or_common_requirement_does_not_start(tools):
    run = tools.ctx.run_context
    run.get_application_issues.return_value = [ApplicationIssue('missing_plan', '请添加计划', 'daily')]
    with pytest.raises(ValueError, match='请添加计划'):
        tools.prepare('start_task', {'app_id': 'daily'}, 1)
    run.get_application_issues.return_value = [ApplicationIssue('game_path', '请设置游戏路径', 'one_dragon')]
    with pytest.raises(ValueError, match='请设置游戏路径'):
        tools.prepare('start_task', {'app_id': 'one_dragon'}, 1)
    run.get_group_issues.assert_not_called()
    run.submit_application.assert_not_called()


def test_group_preflight_distinguishes_missing_config_and_changed_selection(tools):
    group = SimpleNamespace(app_list=[SimpleNamespace(app_id='daily', enabled=True),
                                      SimpleNamespace(app_id='coffee', enabled=True)])
    tools.ctx.app_group_manager.get_one_dragon_group_config = lambda idx: group
    run = tools.ctx.run_context
    run.get_group_issues.return_value = [ApplicationIssue('missing_plan', '请添加计划', 'daily')]
    request = tools.prepare('start_task', {'app_id': 'one_dragon'}, 1)
    assert '跳过' in request.details and '每日' in request.details and '请添加计划' in request.details
    run.get_group_issues.return_value = []
    with pytest.raises(ValueError, match='改变'):
        tools.execute(request)
    request = tools.prepare('start_task', {'app_id': 'one_dragon'}, 1)
    group.app_list[1].enabled = False
    with pytest.raises(ValueError, match='改变'):
        tools.execute(request)
    run.submit_application.assert_not_called()


def test_group_preflight_does_not_submit_empty_or_broken_group(tools):
    run = tools.ctx.run_context
    run.get_group_issues.return_value = [ApplicationIssue('config_error', 'private config text', 'daily')]
    with pytest.raises(ValueError) as exc:
        tools.prepare('start_task', {'app_id': 'one_dragon'}, 1)
    assert 'private' not in str(exc.value)
    run.get_group_issues.return_value = [ApplicationIssue('missing_plan', '先添加计划', 'daily')]
    with pytest.raises(ValueError, match='先添加计划'):
        tools.prepare('start_task', {'app_id': 'one_dragon'}, 1)
    tools.ctx.app_group_manager.get_one_dragon_group_config = lambda idx: SimpleNamespace(app_list=[])
    with pytest.raises(ValueError, match='启用'):
        tools.prepare('start_task', {'app_id': 'one_dragon'}, 1)
    run.submit_application.assert_not_called()


def test_actual_run_result_honors_skips_current_account_and_tool_data_limits(tools):
    result = tools.execute(tools.prepare('start_task', {'app_id': 'one_dragon'}, 1))
    future = tools.ctx.run_context.submit_application.return_value
    future.set_result(ApplicationRunResult(
        RunFinishReason.COMPLETED, 'one_dragon', 1, 'one_dragon', operation_result=OperationResult(True),
        task_results=(TaskOutcome('daily', 1, 'one_dragon', 'succeeded', '已领取'),
                      TaskOutcome('charge', 1, 'one_dragon', 'skipped', '先添加体力计划'))))
    actual = tools.read('get_run_result', {'request_id': result['request_id']}, 1)
    assert actual['state'] == 'partial' and actual['success'] is False
    assert actual['tasks'][0]['name'] == '每日'
    assert actual['tasks'][1]['status'] == '先添加体力计划'
    assert 'owner' not in str(actual)
    tools.forget_account(1)
    assert not tools.read('get_run_result', {'request_id': result['request_id']}, 1)['ok']


def test_history_detail_is_paginated_and_hides_other_accounts_and_sensitive_errors(tools):
    tools.ctx.execution_history.snapshot = lambda: [
        {'id': 'h1', 'app_id': 'one_dragon', 'instance_idx': 1, 'state': 'completed', 'status': '另一个账号的内容',
         'tasks': [
             {'instance_idx': 1, 'app_id': 'daily', 'state': 'succeeded', 'status': '正常', 'private': '不可见'},
             {'instance_idx': 2, 'app_id': 'only_other', 'state': 'failed', 'status': '另一个账号的内容'},
             {'instance_idx': 1, 'app_id': 'charge', 'state': 'skipped', 'status': 'Cookie: PRIVATE'},
         ]},
        {'id': 'h2', 'app_id': 'one_dragon', 'instance_idx': 2, 'state': 'failed', 'tasks': []}]
    overview = tools.read('get_execution_history', {}, 1)
    assert overview['items'][0]['outcome'] == 'partial'
    assert overview['items'][0]['counts'] == {'succeeded': 1, 'skipped': 1}
    assert tools.snapshot(1)['recent_runs'][0]['outcome'] == 'partial'
    first = tools.read('get_execution_history', {'report_id': 'h1', 'limit': 1}, 1)
    assert first['items'][0]['name'] == '每日' and first['next_offset'] == 1
    second = tools.read('get_execution_history', {'report_id': 'h1', 'offset': 1}, 1)
    assert second['items'][0]['state'] == 'skipped' and second['next_offset'] is None
    for secret in ('另一个账号', 'only_other', '不可见', 'PRIVATE'):
        assert secret not in str((overview, first, second))
    assert not tools.read('get_execution_history', {'report_id': 'h2'}, 1)['ok']
    tools.ctx.run_context.submit_application.assert_not_called()


@pytest.mark.parametrize('detail', [True, False])
def test_history_charts_and_checklist_use_actual_outcomes(detail):
    from zzz_od.ai.generative_ui.datasets import DataCatalog
    catalog = DataCatalog()
    rows = ([{'name': '体力计划', 'state': 'skipped'}, {'name': '咖啡店', 'state': 'succeeded'}] if detail else
            [{'name': '今天', 'state': 'completed', 'outcome': 'partial'}, {'name': '昨天', 'state': 'completed'}])
    ref = catalog.record('get_execution_history', {'ok': True, 'kind': 'tasks' if detail else 'reports',
                                                   'items': rows, 'total': 2})[0]['id']
    chart, _ = catalog.resolve(ref, 'chart')
    checklist, _ = catalog.resolve(ref, 'checklist')
    assert [row['done'] for row in checklist['items']] == [False, True]
    counts = dict(zip(chart['labels'], chart['series'][0]['values'], strict=True))
    assert counts['跳过' if detail else '部分完成'] == 1
    assert sum(counts.values()) == 2


def test_live_progress_exposes_only_matching_future_and_current_account(tools):
    result = tools.execute(tools.prepare('start_task', {'app_id': 'daily'}, 1))
    progress = {'phase': 'PAUSED', 'instance_idx': 1, 'tasks': [
        {'app_id': 'daily', 'instance_idx': 1, 'state': 'running', 'status': ''},
        {'app_id': 'other', 'instance_idx': 2, 'state': 'succeeded', 'status': '不应公开'}]}
    tools.ctx.run_context.submission_progress = Mock(return_value=progress)
    data = tools.read('get_run_result', {'request_id': result['request_id']}, 1)
    assert data['phase'] == 'PAUSED' and len(data['tasks']) == 1
    assert '不应公开' not in str(data)
    tools.ctx.run_context.submission_progress.assert_called_once_with(tools.ctx.run_context.submit_application.return_value)


def test_account_change_rejects_old_confirmation(tools):
    request = tools.prepare('start_task', {'app_id': 'daily'}, 1)
    tools.ctx.current_instance_idx = 2
    with pytest.raises(ValueError, match='账号'):
        tools.execute(request)
    tools.ctx.run_context.submit_application.assert_not_called()


def test_busy_rejection_never_queues_an_agent_task(tools):
    request = tools.prepare('start_task', {'app_id': 'daily'}, 1)
    tools.ctx.run_context.submit_application.return_value = None
    assert tools.execute(request)['state'] == 'not_started'
    tools.ctx.run_context.is_busy = True
    with pytest.raises(ValueError, match='忙|已有'):
        tools.prepare('start_task', {'app_id': 'daily'}, 1)


def test_schedule_edit_cannot_overwrite_concurrent_changes(tools):
    original = ScheduleTask(id='p1', name='日常', instance_idx=1, app_id='daily')
    tools.schedules.service.tasks = [original]
    request = tools.prepare('save_schedule', {'id': 'p1', 'name': '新计划', 'app_id': 'daily', 'time': '15:00'}, 1)
    tools.schedules.service.tasks = [replace(original, name='用户刚改过')]
    with pytest.raises(ValueError, match='计划已改变'):
        tools.execute(request)
    tools.schedules.upsert.assert_not_called()


def test_schedule_creation_uses_existing_host_and_current_account(tools):
    request = tools.prepare('save_schedule', {'name': '早间任务', 'app_id': 'daily', 'time': '09:00'}, 1)
    assert request.task.instance_idx == 1
    assert '09:00' in request.details and '电脑本地时间' in request.details
    assert tools.execute(request)['state'] == 'saved'
    tools.schedules.upsert.assert_called_once_with(request.task)


def test_control_is_bound_to_specific_root_run(tools):
    request = tools.prepare('control_task', {'run_id': 'r1', 'action': 'stop'}, 1)
    tools.ctx.run_context.control_execution.return_value = False
    assert tools.execute(request)['state'] == 'not_applied'
    tools.ctx.run_context.control_execution.assert_called_once_with('r1', 1, 'stop')


@pytest.mark.parametrize('operation', [None, OperationResult(False, '业务失败')])
def test_completed_wrapper_without_successful_operation_is_not_reported_as_completed(tools, operation):
    request = tools.prepare('start_task', {'app_id': 'daily'}, 1)
    result = tools.execute(request)
    tools.ctx.run_context.submit_application.return_value.set_result(
        ApplicationRunResult(RunFinishReason.COMPLETED, 'daily', 1, 'one_dragon', operation_result=operation))
    final = tools.read('get_run_result', {'request_id': result['request_id']}, 1)
    assert final['state'] == 'failed' and not final['success']


def test_schedule_confirmation_describes_existing_skip_policy(tools):
    tools.schedules.service.tasks = [
        ScheduleTask(id='p1', name='日常', instance_idx=1, app_id='daily', busy_policy='skip')]
    request = tools.prepare('save_schedule', {'id': 'p1', 'name': '日常', 'app_id': 'daily', 'time': '15:00'}, 1)
    assert '忙碌时跳过' in request.details


def test_task_search_and_summary_do_not_include_full_state(tools):
    summary = tools.read('get_account_state', {'section': 'summary'}, 1)
    assert 'runtime' in summary and 'applications' not in summary and 'schedules' not in summary
    result = tools.read('list_tasks', {'query': '每日', 'limit': 1}, 1)
    assert result['ok'] and result['total'] == 2 and result['next_offset'] == 1
    second = tools.read('list_tasks', {'query': '每日', 'limit': 1, 'offset': 1}, 1)
    assert second['items'][0]['id'] != result['items'][0]['id'] and second['next_offset'] is None
    assert tools.read('list_tasks', {'app_id': 'daily'}, 1)['items'][0]['name'] == '每日'


def test_schedules_and_history_filter_current_account_and_bound_fields(tools):
    tools.schedules.service.tasks = [
        ScheduleTask(id='p1', name='日常', instance_idx=1, app_id='daily'),
        ScheduleTask(id='p2', name='私人计划', instance_idx=2, app_id='daily')]
    result = tools.read('list_schedules', {'query': '日常'}, 1)
    assert result['total'] == 1 and result['items'][0]['id'] == 'p1'
    assert tools.read('list_schedules', {'id': 'p2'}, 1)['items'] == []
    tools.ctx.execution_history.snapshot = lambda: [
        {'id': 'h1', 'instance_idx': 1, 'app_id': 'daily', 'state': 'failed', 'private': 'cookie'},
        {'id': 'h2', 'instance_idx': 2, 'app_id': 'daily', 'state': 'completed'}]
    history = tools.read('get_execution_history', {'state': 'failed', 'limit': 1}, 1)
    assert history['total'] == 1 and history['items'][0]['id'] == 'h1'
    assert 'cookie' not in str(history) and 'private' not in str(history)
    with pytest.raises(ValueError):
        tools.read('list_tasks', {'limit': True}, 1)
    with pytest.raises(ValueError):
        tools.read('list_tasks', {'instance_idx': 2}, 1)
