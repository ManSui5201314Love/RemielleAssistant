"""通过真实状态机和运行上下文验证失败汇总，不连接游戏。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from one_dragon.base.config.one_dragon_config import InstanceRun, OneDragonInstance
from one_dragon.base.controller.controller_base import GameWindowNotReadyError
from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunContext,
    RunFinishReason,
)
from one_dragon.base.operation.application.group_application import GroupApplication
from one_dragon.base.operation.application_run_record import (
    AppRunRecord,
    AppRunRecordPeriod,
)
from one_dragon.base.operation.one_dragon_app import OneDragonApp
from one_dragon.base.operation.operation import Operation
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.utils.log_utils import log
from zzz_od.application.charge_plan.charge_plan_run_record import ChargePlanRunRecord


@pytest.fixture
def execution(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Any]]:
    """仅替换窗口检查和截图，保留实际节点图、循环与结束原因判定。"""
    monkeypatch.setattr(Operation, '_add_check_game_node', lambda self, node: node)
    monkeypatch.setattr(Operation, 'screenshot', lambda self: None)
    contexts: list[ApplicationRunContext] = []

    def create(outcomes: dict[int, list[bool | Exception]], root_kind: str = 'one_dragon') -> Any:
        instances = [OneDragonInstance(idx, f'账号{idx}', idx == 1, True) for idx in outcomes]
        ctx = MagicMock()
        ctx.debug_trace_bus = None
        ctx.notify_config.enable_notify = False
        ctx.ready_for_application = True
        ctx.current_instance_idx = instances[0].idx
        ctx.controller.init_before_context_run.return_value = True
        ctx.game_account_config.is_different_game_path.return_value = False
        ctx.one_dragon_config = SimpleNamespace(
            instance_run=InstanceRun.ALL.value.value,
            instance_list_in_od=instances,
            current_active_instance=instances[0],
            temp_instance_indices=None,
        )
        def switch(instance_idx: int) -> None:
            ctx.current_instance_idx = instance_idx
            ctx.one_dragon_config.current_active_instance = next(item for item in instances if item.idx == instance_idx)
        ctx.switch_instance.side_effect = switch
        run_context = ApplicationRunContext(ctx)
        contexts.append(run_context)
        run_context.event_bus = MagicMock()
        ctx.run_context = run_context
        called: list[tuple[int, int]] = []
        children: dict[tuple[int, int], MagicMock] = {}
        configs: dict[int, Any] = {}
        for instance_idx, results in outcomes.items():
            configs[instance_idx] = SimpleNamespace(app_list=[SimpleNamespace(app_id=f'child_{idx}', enabled=True) for idx in range(len(results))])
            for child_idx, outcome in enumerate(results):
                child = MagicMock(app_id=f'child_{child_idx}', op_name=f'任务{child_idx}')
                def execute(instance_idx: int = instance_idx, child_idx: int = child_idx, outcome: bool | Exception = outcome) -> OperationResult:
                    called.append((instance_idx, child_idx))
                    if isinstance(outcome, Exception):
                        raise outcome
                    return OperationResult(outcome, '完成' if outcome else '任务失败')
                child.execute.side_effect = execute
                children[instance_idx, child_idx] = child
        ctx.app_group_manager.get_group_config.side_effect = lambda instance_idx, group_id: configs[instance_idx]
        for child_idx in range(max(map(len, outcomes.values()), default=0)):
            run_context.registry_application(SimpleNamespace(
                app_id=f'child_{child_idx}', app_name=f'任务{child_idx}',
                default_group=True, internal_app=False, need_notify=False,
                create_application=lambda instance_idx, group_id, child_idx=child_idx: children[instance_idx, child_idx],
                get_run_record=MagicMock(return_value=None),
            ))
        switch_account = MagicMock()
        switch_account.execute.return_value = OperationResult(True)
        # Application 构造时会读取运行记录，先注册真实入口工厂。
        run_context.registry_application(SimpleNamespace(
            app_id='one_dragon', app_name='测试入口', default_group=False,
            internal_app=True, need_notify=False,
            create_application=lambda instance_idx, group_id: root,
            get_run_record=MagicMock(return_value=None),
        ))
        root = (GroupApplication(ctx, 'one_dragon') if root_kind == 'group'
                else OneDragonApp(ctx, op_to_switch_account=switch_account))
        root_id = 'group_entry' if root_kind == 'group' else 'one_dragon'
        run_context.registry_application(SimpleNamespace(
            app_id=root_id, app_name='测试入口', default_group=False, internal_app=True, need_notify=False,
            create_application=lambda instance_idx, group_id: root,
            get_run_record=MagicMock(return_value=None),
        ))
        return SimpleNamespace(ctx=ctx, runtime=run_context, root=root, root_id=root_id,
                               called=called, children=children, configs=configs, switch_account=switch_account)

    yield create
    for context in contexts:
        context.after_app_shutdown()


def run(host: Any) -> RunFinishReason:
    """运行实际应用入口并获取最终原因。"""
    return host.runtime.run_application(host.root_id, host.ctx.current_instance_idx, 'one_dragon').finish_reason


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
@pytest.mark.parametrize('outcomes, expected', [
    ([True, True], RunFinishReason.COMPLETED),
    ([False, True], RunFinishReason.FAILED),
    ([False, False], RunFinishReason.FAILED),
    ([], RunFinishReason.COMPLETED),
], ids=['success', 'partial-failure', 'all-failed', 'empty-group'])
def test_group_and_one_dragon_aggregate_final_result(execution: Callable[..., Any], root_kind: str, outcomes: list[bool], expected: RunFinishReason) -> None:
    host = execution({1: outcomes}, root_kind)
    assert run(host) == expected
    assert host.called == [(1, idx) for idx in range(len(outcomes))]
    assert host.runtime.last_application_result.success == (expected == RunFinishReason.COMPLETED)


@pytest.mark.parametrize('outcomes, expected', [
    ({1: [False, True], 2: [True, True], 3: [True]}, RunFinishReason.FAILED),
    ({1: [False], 2: [False], 3: [False]}, RunFinishReason.FAILED),
    ({1: [], 2: [True], 3: [True]}, RunFinishReason.COMPLETED),
])
def test_one_dragon_visits_remaining_tasks_and_accounts_before_result(execution: Callable[..., Any], outcomes: dict[int, list[bool]], expected: RunFinishReason) -> None:
    host = execution(outcomes)
    assert run(host) == expected
    assert host.called == [(instance_idx, idx) for instance_idx, results in outcomes.items() for idx in range(len(results))]
    assert host.switch_account.execute.call_count == len(outcomes)
    assert host.ctx.current_instance_idx == 1


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
def test_repeated_execution_does_not_inherit_previous_failures(execution: Callable[..., Any], root_kind: str) -> None:
    host = execution({1: [False]}, root_kind)
    assert run(host) == RunFinishReason.FAILED
    host.children[1, 0].execute.side_effect = lambda: OperationResult(True)
    assert run(host) == RunFinishReason.COMPLETED


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
def test_stopping_during_last_child_is_never_completed(execution: Callable[..., Any], root_kind: str) -> None:
    host = execution({1: [True], 2: [True]}, root_kind)
    def stop() -> OperationResult:
        host.called.append((1, 0))
        host.runtime.stop_running()
        return OperationResult(True, '子任务恰好完成')
    host.children[1, 0].execute.side_effect = stop
    assert run(host) == RunFinishReason.STOPPED
    assert host.called == [(1, 0)]
    assert not host.runtime.last_application_result.success


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
def test_child_exception_records_failure_and_continues(execution: Callable[..., Any], root_kind: str) -> None:
    host = execution({1: [RuntimeError('子任务异常'), True], 2: [True]}, root_kind)
    assert run(host) == RunFinishReason.FAILED
    expected = [(1, 0), (1, 1)] + ([(2, 0)] if root_kind == 'one_dragon' else [])
    assert host.called == expected


def test_disabled_and_already_done_children_are_not_failures(execution: Callable[..., Any]) -> None:
    host = execution({1: [False, False]}, 'group')
    host.configs[1].app_list[0].enabled = False
    host.runtime._application_factory_map['child_1'].get_run_record.return_value = SimpleNamespace(check_and_update_status=lambda: None, is_done=True)
    assert run(host) == RunFinishReason.COMPLETED
    assert not host.called
    assert host.runtime.last_run_result.outcome == 'skipped'


@pytest.mark.parametrize('enabled', [True, False])
def test_missing_child_is_reported_only_when_enabled(execution: Callable[..., Any], enabled: bool) -> None:
    host = execution({1: [True, True]}, 'group')
    del host.runtime._application_factory_map['child_0']
    host.configs[1].app_list[0].enabled = enabled
    assert run(host) == (RunFinishReason.FAILED if enabled else RunFinishReason.COMPLETED)
    assert host.called == [(1, 1)]
    if enabled:
        assert host.runtime.last_application_result.data['failed_apps'][0]['app_id'] == 'child_0'
        assert host.runtime.last_run_result.task_results[0].state == 'failed'


def test_child_exception_restores_parent_context_before_next_task(execution: Callable[..., Any]) -> None:
    host = execution({1: [RuntimeError('损坏配置'), True]}, 'group')
    host.runtime.current_group_id = 'parent_group'
    host.runtime.current_app_id = 'parent_app'
    host.root.get_group_config()
    host.root.run_app()
    assert host.runtime.current_group_id == 'parent_group'
    assert host.runtime.current_app_id == 'parent_app'
    host.root.run_app()
    assert host.called == [(1, 0), (1, 1)]


def test_child_factory_exception_cannot_be_silently_skipped(execution: Callable[..., Any]) -> None:
    host = execution({1: [True, True]}, 'group')
    host.runtime._application_factory_map['child_0'].create_application = MagicMock(side_effect=ValueError('无效配置'))
    assert run(host) == RunFinishReason.FAILED
    assert host.called == [(1, 1)]
    assert 'ValueError' in host.runtime.last_application_result.data['failed_apps'][0]['status']


def test_preparation_blocks_before_controller_and_application_creation(execution):
    host = execution({1: [True]}, 'group')
    host.runtime.get_application_issues = MagicMock(return_value=[ApplicationIssue('missing_plan', '尚未添加计划', host.root_id)])
    result = host.runtime.run_application(host.root_id, 1, 'one_dragon')
    assert result.finish_reason == RunFinishReason.NOT_STARTED
    assert '尚未添加计划' in result.status
    host.ctx.controller.init_before_context_run.assert_not_called()
    assert not host.called
    assert not host.runtime.is_busy


def test_unconfigured_child_is_skipped_and_other_tasks_continue(execution):
    host = execution({1: [True, True]}, 'group')
    host.runtime.get_application_issues = MagicMock(side_effect=lambda key, *args: [ApplicationIssue('missing_plan', '尚未添加计划', key)] if key == 'child_0' else [])
    host.runtime.recover_for_next_application = MagicMock(return_value=OperationResult(True))
    assert run(host) == RunFinishReason.COMPLETED
    assert host.called == [(1, 1)]
    host.runtime.recover_for_next_application.assert_not_called()
    assert host.runtime.task_results[0]['state'] == 'skipped'
    assert '尚未添加计划' in host.runtime.task_results[0]['status']


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
def test_skipped_child_preserves_name_and_reason_in_summary_and_log(execution, caplog, root_kind):
    host = execution({1: [True, True]}, root_kind)
    reason = '尚未添加计划，请先选择副本、次数和战斗配置'
    host.runtime.get_application_issues = MagicMock(side_effect=lambda key, *args: [
        ApplicationIssue('missing_plan', reason, key)
    ] if key == 'child_0' else [])
    log.addHandler(caplog.handler)
    try:
        assert run(host) == RunFinishReason.COMPLETED
    finally:
        log.removeHandler(caplog.handler)
    status = host.runtime.last_application_result.status
    assert '任务0' in status and reason in status
    assert host.called == [(1, 1)]
    assert '跳过' in status
    assert host.runtime.task_results[0]['state'] == 'skipped'
    diagnostic = next((record.getMessage() for record in caplog.records
                       if reason in record.getMessage() and 'child_0' in record.getMessage()), '')
    assert 'one_dragon' in diagnostic and '1' in diagnostic


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
@pytest.mark.parametrize('code', ['missing_plan', 'missing_model', 'missing_battle', 'missing_team', 'missing_profile', 'invalid_plan'])
def test_known_configuration_gaps_are_skipped_and_never_executed(execution, root_kind, code):
    host = execution({1: [True, True]}, root_kind)
    host.runtime.get_application_issues = MagicMock(side_effect=lambda key, *args: [
        ApplicationIssue(code, '请先完成任务配置', key)
    ] if key == 'child_0' else [])
    assert run(host) == RunFinishReason.COMPLETED
    assert host.called == [(1, 1)]
    assert host.runtime.task_results[0]['state'] == 'skipped'


@pytest.mark.parametrize('code', ['config_error', 'account_mismatch', 'unknown_problem'])
def test_unexpected_preparation_errors_are_not_hidden_as_configuration_skips(execution, code):
    host = execution({1: [True, True]}, 'group')
    host.runtime.get_application_issues = MagicMock(side_effect=lambda key, *args: [
        ApplicationIssue(code, '需要排查的异常', key)
    ] if key == 'child_0' else [])
    assert run(host) == RunFinishReason.FAILED
    assert host.called == [(1, 1)]
    assert host.runtime.task_results[0]['state'] == 'blocked'


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
def test_configuration_skip_does_not_hide_a_later_execution_failure(execution, root_kind):
    host = execution({1: [True, False, True]}, root_kind)
    host.runtime.get_application_issues = MagicMock(side_effect=lambda key, *args: [
        ApplicationIssue('missing_plan', '尚未添加计划', key)
    ] if key == 'child_0' else [])
    assert run(host) == RunFinishReason.FAILED
    assert host.called == [(1, 1), (1, 2)]
    states = [item['state'] for item in host.runtime.task_results]
    assert states == ['skipped', 'failed', 'succeeded']


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
def test_nested_configuration_skip_reaches_final_summary(execution, root_kind):
    host = execution({1: [True]}, root_kind)
    skipped = {'app_id': 'charge_plan', 'app_name': '咖啡后体力计划', 'status': '尚未添加计划'}
    host.children[1, 0].execute.side_effect = lambda: OperationResult(True, '咖啡已完成', {'skipped_apps': [skipped]})
    assert run(host) == RunFinishReason.COMPLETED
    assert '咖啡后体力计划' in host.runtime.last_application_result.status
    assert '尚未添加计划' in host.runtime.last_application_result.status


def test_repeated_run_clears_previous_configuration_skips(execution):
    host = execution({1: [True]}, 'one_dragon')
    host.runtime.get_application_issues = MagicMock(side_effect=lambda key, *args: [
        ApplicationIssue('missing_plan', '尚未添加计划', key)
    ] if key == 'child_0' else [])
    assert run(host) == RunFinishReason.COMPLETED
    assert '跳过' in host.runtime.last_application_result.status
    host.runtime.get_application_issues.return_value = []
    host.runtime.get_application_issues.side_effect = None
    assert run(host) == RunFinishReason.COMPLETED
    assert host.runtime.last_application_result.status == '全部结束'


def test_enabled_task_configuration_is_checked_before_controller_start(execution):
    host = execution({1: [True, True]}, 'one_dragon')
    events = []
    def check(key, *args):
        events.append(key)
        return [ApplicationIssue('missing_plan', '尚未添加计划', key)] if key == 'child_0' else []
    host.runtime.get_application_issues = MagicMock(side_effect=check)
    host.ctx.controller.init_before_context_run.side_effect = lambda: events.append('controller') or True
    assert run(host) == RunFinishReason.COMPLETED
    assert events.index('child_0') < events.index('controller')
    assert host.called == [(1, 1)]


@pytest.mark.parametrize('record_cls', [AppRunRecord, ChargePlanRunRecord])
@pytest.mark.parametrize('day', ['20261204', '20261205'])
def test_preflight_checks_enabled_configuration_despite_old_success_without_resetting_records(execution, record_cls, day):
    host = execution({1: [True]}, 'group')
    record = record_cls.__new__(record_cls)
    record.run_status = AppRunRecord.STATUS_SUCCESS
    record.dt = day
    record.record_period = AppRunRecordPeriod.DAILY
    record.get_current_dt = MagicMock(return_value='20261205')
    record.data = {'current_charge_power_snapshot': [123, 456]}
    record.reset_record = MagicMock()
    record.save = MagicMock()
    host.runtime._application_factory_map['child_0'].get_run_record.return_value = record
    missing = ApplicationIssue('missing_plan', '尚未添加计划', 'child_0')
    host.runtime.get_application_issues = MagicMock(return_value=[missing])
    assert record.is_done
    assert host.runtime.get_group_issues(1, 'one_dragon') == [missing]
    host.runtime.get_application_issues.assert_called_once_with('child_0', 1, 'one_dragon')
    record.reset_record.assert_not_called()
    record.save.assert_not_called()
    assert record.data == {'current_charge_power_snapshot': [123, 456]}


def test_bad_child_record_during_preflight_does_not_abort_remaining_tasks(execution):
    host = execution({1: [True, True]}, 'group')
    host.runtime._application_factory_map['child_0'].get_run_record.side_effect = ValueError('运行记录损坏')
    assert run(host) == RunFinishReason.FAILED
    assert host.called == [(1, 1)]
    assert '运行记录损坏' in host.runtime.last_application_result.status


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
def test_recovery_failure_preserves_earlier_configuration_skip_audit(execution, root_kind):
    host = execution({1: [True, False, True]}, root_kind)
    host.runtime.get_application_issues = MagicMock(side_effect=lambda key, *args: [
        ApplicationIssue('missing_plan', '尚未添加计划', key)
    ] if key == 'child_0' else [])
    host.runtime.recover_for_next_application = MagicMock(return_value=OperationResult(False, '返回大世界超时'))
    assert run(host) == RunFinishReason.FAILED
    result = host.runtime.last_application_result
    data = result.data if root_kind == 'group' else result.data['failed_instances'][0]['data']
    assert data['skipped_apps'][0]['app_id'] == 'child_0'
    assert data['failed_apps'][0]['app_id'] == 'child_1'


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
def test_failed_child_preserves_actual_reason_in_final_summary(execution, root_kind):
    host = execution({1: [False, True]}, root_kind)
    reason = '副本未找到出战按钮'
    host.children[1, 0].execute.side_effect = lambda: OperationResult(False, reason)
    assert run(host) == RunFinishReason.FAILED
    status = host.runtime.last_application_result.status
    assert '任务0' in status and reason in status


def test_blocked_application_exposes_serializable_issue_details(execution):
    import json
    host = execution({1: [True]}, 'group')
    host.runtime.get_application_issues = MagicMock(return_value=[ApplicationIssue('missing_plan', '请先配置', host.root_id)])
    assert run(host) == RunFinishReason.NOT_STARTED
    payload = json.loads(json.dumps(host.runtime.last_application_result.data))
    assert payload['issues'][0]['code'] == 'missing_plan'
    assert not host.called


def test_direct_unconfigured_request_returns_not_started_and_records_a_skip(execution):
    host = execution({1: [True]}, 'group')
    host.runtime.get_application_issues = MagicMock(return_value=[ApplicationIssue('missing_plan', '尚未添加计划', host.root_id)])
    result = host.runtime.run_application(host.root_id, 1, 'one_dragon')
    assert result.finish_reason == RunFinishReason.NOT_STARTED
    assert result.operation_result.data['configuration_skipped'] is True
    assert host.runtime.task_results[0]['state'] == 'skipped'
    host.ctx.controller.init_before_context_run.assert_not_called()


@pytest.mark.parametrize('recovered', [True, False])
def test_recover_before_next_task_or_abort_remaining_group(execution, recovered):
    host = execution({1: [False, True, True]}, 'group')
    def recover(app_id):
        assert host.called == [(1, 0)]
        return OperationResult(recovered, '已返回大世界' if recovered else '返回大世界超时')
    host.runtime.recover_for_next_application = MagicMock(side_effect=recover)
    assert run(host) == RunFinishReason.FAILED
    assert host.called == ([(1, 0), (1, 1), (1, 2)] if recovered else [(1, 0)])
    host.runtime.recover_for_next_application.assert_called_once_with('child_1')
    if not recovered:
        assert all(item['state'] == 'blocked' for item in host.runtime.task_results[1:])


def test_user_stop_never_starts_recovery_or_following_child(execution):
    host = execution({1: [False, True]}, 'group')
    host.runtime.recover_for_next_application = MagicMock(return_value=OperationResult(True))
    def stop():
        host.called.append((1, 0))
        host.runtime.stop_running()
        return OperationResult(False, '人工结束')
    host.children[1, 0].execute.side_effect = stop
    assert run(host) == RunFinishReason.STOPPED
    assert host.called == [(1, 0)]
    host.runtime.recover_for_next_application.assert_not_called()


@pytest.mark.parametrize('root_kind', ['group', 'one_dragon'])
def test_window_loss_cannot_interrupt_remaining_tasks_or_failure_summary(execution: Callable[..., Any], monkeypatch: pytest.MonkeyPatch, root_kind: str) -> None:
    host = execution({1: [False, True], 2: [True]}, root_kind)
    window_lost = False

    def fail_with_closed_window() -> OperationResult:
        nonlocal window_lost
        window_lost = True
        host.called.append((1, 0))
        return OperationResult(False, '子任务丢失游戏窗口')

    def screenshot(self: Operation) -> None:
        if window_lost:
            raise GameWindowNotReadyError('窗口已关闭')

    host.children[1, 0].execute.side_effect = fail_with_closed_window
    monkeypatch.setattr(Operation, 'screenshot', screenshot)
    assert run(host) == RunFinishReason.FAILED
    assert host.called == [(1, 0), (1, 1)] + ([(2, 0)] if root_kind == 'one_dragon' else [])
    result = host.runtime.last_application_result
    failures = (result.data if root_kind == 'group'
                else result.data['failed_instances'][0]['data'])
    assert failures['failed_apps'] == [
        {'app_id': 'child_0', 'app_name': '任务0', 'status': '子任务丢失游戏窗口'},
    ]


def test_once_selection_uses_edited_order_and_isolates_account_and_config(execution):
    from one_dragon.base.operation.application.application_selection import (
        ApplicationSelection,
    )

    host = execution({1: [True, True, True], 2: [True, True, True]})
    run_ctx = host.runtime
    host.ctx.one_dragon_config.set_temp_instance_indices = MagicMock()
    host.configs[1].app_list[2].enabled = False
    custom = object()
    ordinary = object()
    run_ctx._application_factory_map['child_2'].get_config = lambda *_: ordinary
    used = []
    original = host.children[1, 2].execute.side_effect

    def check_config():
        used.append(run_ctx.get_config('child_2', 1, 'one_dragon'))
        return original()

    host.children[1, 2].execute.side_effect = check_config
    selection = ApplicationSelection(1, ('child_2', 'child_0'), (('child_2', custom),))
    future = run_ctx.submit_selection(selection, expected_stop_generation=run_ctx.stop_generation)
    result = future.result(timeout=5)
    assert result.outcome == 'completed'
    assert [row.app_id for row in result.task_results] == ['child_2', 'child_0']
    assert host.called == [(1, 2), (1, 0)] and used == [custom]
    assert run_ctx.get_config('child_2', 1, 'one_dragon') is ordinary
    assert [r.enabled for r in host.configs[1].app_list] == [True, True, False]
    assert host.ctx.one_dragon_config.set_temp_instance_indices.call_args.args == (None,)
    assert run(host) == RunFinishReason.COMPLETED
    assert host.called[2:] == [(1, 0), (1, 1), (2, 0), (2, 1), (2, 2)]


def test_once_selection_rejects_other_accounts_and_wrong_stop_generation(execution):
    from one_dragon.base.operation.application.application_selection import (
        ApplicationSelection,
    )

    host = execution({1: [True], 2: [True]})
    rc = host.runtime
    assert rc.submit_selection(ApplicationSelection(2, ('child_0',)), expected_stop_generation=rc.stop_generation) is None
    assert rc.submit_selection(ApplicationSelection(1, ('child_0',)), expected_stop_generation=rc.stop_generation + 1) is None
    for ids in [(), ('one_dragon',), ('child_0', 'child_0'), ('group_daily',)]:
        with pytest.raises(ValueError):
            ApplicationSelection(1, ids)
    assert not host.called and not rc.is_busy


def test_confirmed_skip_is_not_reactivated_if_settings_change_while_running(execution):
    from one_dragon.base.operation.application.application_selection import (
        ApplicationSelection,
    )

    host = execution({1: [True, True, True]})
    host.ctx.one_dragon_config.set_temp_instance_indices = MagicMock()
    selection = ApplicationSelection(1, ('child_2', 'child_0', 'child_1'),
                                     skipped=(('child_0', '缺少计划'), ('child_1', '本周期已完成')))
    result = host.runtime.submit_selection(selection, expected_stop_generation=host.runtime.stop_generation).result(timeout=5)
    assert host.called == [(1, 2)]
    assert [row.state for row in result.task_results] == ['succeeded', 'skipped', 'skipped']
    assert result.outcome == 'partial'
