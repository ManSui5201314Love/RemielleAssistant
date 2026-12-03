"""AI 工具的参数、确认身份、真实运行结果和隐私边界。"""
from concurrent.futures import Future
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from one_dragon.base.config.schedule_config import ScheduleTask
from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult,
    RunFinishReason,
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
        execution_snapshot=lambda: {'run_id': 'r1', 'instance_idx': 1, 'busy': True, 'phase': 'RUNNING'},
        submit_application=Mock(return_value=Future()), control_execution=Mock(return_value=True),
    )
    ctx = SimpleNamespace(current_instance_idx=1, ready_for_application=True, run_context=run,
                          one_dragon_config=SimpleNamespace(instance_list=[SimpleNamespace(idx=1, name='测试账号')]),
                          app_group_manager=SimpleNamespace(get_one_dragon_group_config=lambda idx: SimpleNamespace(app_list=[])),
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
