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
from one_dragon.base.operation.one_dragon_app import OneDragonApp
from one_dragon.base.operation.operation import Operation
from one_dragon.base.operation.operation_base import OperationResult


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


@pytest.mark.parametrize('enabled', [True, False])
def test_missing_child_is_reported_only_when_enabled(execution: Callable[..., Any], enabled: bool) -> None:
    host = execution({1: [True, True]}, 'group')
    del host.runtime._application_factory_map['child_0']
    host.configs[1].app_list[0].enabled = enabled
    assert run(host) == (RunFinishReason.FAILED if enabled else RunFinishReason.COMPLETED)
    assert host.called == [(1, 1)]
    if enabled:
        assert host.runtime.last_application_result.data['failed_apps'][0]['app_id'] == 'child_0'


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


def test_unconfigured_child_does_not_block_other_tasks_or_become_success(execution):
    host = execution({1: [True, True]}, 'group')
    host.runtime.get_application_issues = MagicMock(side_effect=lambda key, *args: [ApplicationIssue('missing_plan', '尚未添加计划', key)] if key == 'child_0' else [])
    host.runtime.recover_for_next_application = MagicMock(return_value=OperationResult(True))
    assert run(host) == RunFinishReason.FAILED
    assert host.called == [(1, 1)]
    host.runtime.recover_for_next_application.assert_not_called()
    assert host.runtime.task_results[0]['state'] == 'blocked'


def test_blocked_application_exposes_serializable_issue_details(execution):
    import json
    host = execution({1: [True]}, 'group')
    host.runtime.get_application_issues = MagicMock(return_value=[ApplicationIssue('missing_plan', '请先配置', host.root_id)])
    assert run(host) == RunFinishReason.NOT_STARTED
    payload = json.loads(json.dumps(host.runtime.last_application_result.data))
    assert payload['issues'][0]['code'] == 'missing_plan'
    assert not host.called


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
