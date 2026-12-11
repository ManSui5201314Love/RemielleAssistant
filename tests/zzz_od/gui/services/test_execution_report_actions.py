from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zzz_od.gui.services.execution_report_actions import (
    inspect_report_task,
    retry_report_task,
)


def fixture():
    run = Mock(is_busy=False, stop_generation=3)
    run.get_run_record.return_value = SimpleNamespace(run_status_under_now=0)
    ctx = SimpleNamespace(ready_for_application=True, current_instance_idx=1,
        one_dragon_config=SimpleNamespace(instance_list=[SimpleNamespace(idx=1)]),
        run_context=run, app_group_manager=Mock(), get_application_issues=Mock(return_value=[]))
    ctx.app_group_manager.get_group_list.return_value = ['daily']
    run.get_application_issues.return_value = []
    return ctx, {'app_id': 'coffee', 'instance_idx': 1, 'group_id': 'daily', 'state': 'failed'}


def test_submit_existing_runner():
    ctx, task = fixture()
    result = retry_report_task(ctx, task)
    assert result.accepted
    ctx.run_context.submit_application.assert_called_once_with('coffee', 1, 'daily', single_instance=True, expected_stop_generation=3)


def test_issues_and_completed_refuse():
    ctx, task = fixture()
    ctx.run_context.get_application_issues.return_value = ['missing']
    assert inspect_report_task(ctx, task).issues == ['missing']
    assert not retry_report_task(ctx, task).accepted
    ctx.run_context.submit_application.assert_not_called()
    ctx.run_context.get_run_record.return_value.run_status_under_now = 1
    assert not inspect_report_task(ctx, task).accepted


def test_account_race_refuses():
    ctx, task = fixture()
    def check(*args):
        ctx.current_instance_idx = 2
        return []
    ctx.run_context.get_application_issues.side_effect = check
    assert not retry_report_task(ctx, task).accepted
    ctx.run_context.submit_application.assert_not_called()


def test_invalid_states_and_fields():
    ctx, task = fixture()
    for state in ['succeeded', 'running', 'disabled', None, 'unknown']:
        assert not retry_report_task(ctx, dict(task, state=state)).accepted
    for changes in [{'app_id': 'one_dragon'}, {'instance_idx': True}, {'group_id': ''}, {'app_id': None}]:
        assert not retry_report_task(ctx, dict(task, **changes)).accepted
    assert not retry_report_task(ctx, None).accepted
    ctx.run_context.submit_application.assert_not_called()


def test_rejections_and_errors():
    ctx, task = fixture()
    ctx.run_context.is_busy = True
    assert not retry_report_task(ctx, task).accepted
    ctx.run_context.is_busy = False
    ctx.run_context.is_app_standalone_available.return_value = False
    assert not retry_report_task(ctx, task).accepted
    ctx.run_context.is_app_standalone_available.return_value = True
    ctx.run_context.get_application_issues.side_effect = ValueError('配置读取失败')
    assert '配置读取失败' in inspect_report_task(ctx, task).message
    ctx.run_context.get_application_issues.side_effect = None
    ctx.run_context.submit_application.return_value = None
    assert not retry_report_task(ctx, task).accepted
    ctx.run_context.submit_application.side_effect = RuntimeError('提交失败')
    assert '提交失败' in retry_report_task(ctx, task).message


def test_stop_generation_race():
    ctx, task = fixture()
    def check(*args):
        ctx.run_context.stop_generation += 1
        return []
    ctx.run_context.get_application_issues.side_effect = check
    assert not retry_report_task(ctx, task).accepted
    ctx.run_context.submit_application.assert_not_called()


@pytest.mark.parametrize('state', ['failed', 'blocked', 'skipped', 'stopped', 'interrupted'])
def test_all_candidate_states(state):
    ctx, task = fixture()
    assert inspect_report_task(ctx, dict(task, state=state)).accepted


@pytest.mark.parametrize('state', ['succeeded', 'running', 'disabled', 'unknown', None, [], {}])
def test_all_invalid_states(state):
    ctx, task = fixture()
    assert not retry_report_task(ctx, dict(task, state=state)).accepted
    ctx.run_context.submit_application.assert_not_called()


@pytest.mark.parametrize('field,value', [('app_id', []), ('app_id', ''), ('instance_idx', '1'),
    ('instance_idx', None), ('instance_idx', False), ('group_id', {}), ('group_id', None)])
def test_bad_fields(field, value):
    ctx, task = fixture()
    task[field] = value
    assert not retry_report_task(ctx, task).accepted
    ctx.run_context.submit_application.assert_not_called()


@pytest.mark.parametrize('condition', ['deleted', 'other', 'preparing', 'not_ready', 'group', 'unregistered', 'internal'])
def test_safety_conditions(condition):
    ctx, task = fixture()
    if condition == 'deleted':
        ctx.one_dragon_config.instance_list = []
    elif condition == 'other':
        ctx.current_instance_idx = 2
    elif condition == 'preparing':
        ctx.run_context.is_busy = True
    elif condition == 'not_ready':
        ctx.ready_for_application = False
    elif condition == 'group':
        ctx.app_group_manager.get_group_list.return_value = []
    elif condition == 'unregistered':
        ctx.run_context.is_app_registered.return_value = False
    elif condition == 'internal':
        ctx.run_context.is_app_standalone_available.return_value = False
    assert not retry_report_task(ctx, task).accepted
    ctx.run_context.submit_application.assert_not_called()
