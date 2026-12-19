from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import MagicMock, PropertyMock

import pytest

from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunContext,
    ApplicationRunContextStateEnum,
    ApplicationRunContextStateEventEnum,
    RunFinishReason,
)
from one_dragon.base.operation.operation_base import OperationResult


@pytest.fixture
def execution() -> tuple[ApplicationRunContext, MagicMock, MagicMock]:
    """仅使用假控制器，不初始化游戏、OCR 或键盘监听。"""
    ctx = MagicMock()
    ctx.ready_for_application = True
    ctx.current_instance_idx = 1
    ctx.controller.init_before_context_run.return_value = True
    ctx.one_dragon_config.temp_instance_indices = [9]
    app = MagicMock()
    app.execute.return_value = OperationResult(True, '完成')
    rc = ApplicationRunContext(ctx)
    rc.registry_application(SimpleNamespace(
        app_id='daily', app_name='日常', default_group=False,
        internal_app=False, need_notify=False,
        create_application=MagicMock(return_value=app),
    ))
    yield rc, ctx, app
    rc.after_app_shutdown()


def test_result_holds_its_own_task_details_after_next_run(execution) -> None:
    rc, _, app = execution
    first = rc.run_application('daily', 1, 'one_dragon')
    app.execute.return_value = OperationResult(False, '识别失败')
    second = rc.run_application('daily', 1, 'one_dragon')
    assert first.outcome == 'completed' and second.outcome == 'failed'
    assert first.task_results[0].state == 'succeeded'
    assert first.task_results[0].status == '完成'
    assert second.task_results[0].status == '识别失败'
    assert second.task_results[0].instance_idx == 1
    assert first.run_id != second.run_id


def test_exception_closes_running_child_in_result_even_without_report(execution) -> None:
    rc, _, app = execution
    app.execute.side_effect = RuntimeError('测试中断')
    result = rc.run_application('daily', 1, 'one_dragon')
    assert result.finish_reason == RunFinishReason.FAILED
    assert result.task_results[0].state == 'failed'
    assert '测试中断' in result.task_results[0].status


def test_stopped_thread_keeps_run_ownership_until_cleanup(execution) -> None:
    rc, ctx, app = execution
    entered, finish = Event(), Event()

    def execute() -> OperationResult:
        entered.set()
        assert finish.wait(3)
        return OperationResult(True, '完成收尾')

    app.execute.side_effect = execute
    with ThreadPoolExecutor(max_workers=1) as worker:
        future = worker.submit(rc.run_application, 'daily', 1, 'one_dragon')
        try:
            assert entered.wait(3)
            rc.stop_running()
            assert rc.is_context_stop
            assert rc.is_busy
            rejected = rc.run_application('daily', 2, 'one_dragon')
            assert rejected.finish_reason == RunFinishReason.NOT_STARTED
            ctx.switch_instance.assert_not_called()
            assert app.execute.call_count == 1
        finally:
            finish.set()
        assert future.result(timeout=3).finish_reason == RunFinishReason.STOPPED
    assert not rc.is_busy


def test_progress_is_bound_to_submission_and_detached(execution) -> None:
    rc, _, app = execution
    entered, release = Event(), Event()

    def execute() -> OperationResult:
        entered.set()
        assert release.wait(3)
        return OperationResult(True, '完成')

    app.execute.side_effect = execute
    future = rc.submit_application('daily', 1, 'one_dragon')
    try:
        assert entered.wait(3)
        frame = rc.monitor_frame()
        assert frame.is_busy and frame.is_context_running
        assert frame.run_id == rc.execution_snapshot()['run_id']
        assert frame.last_run_result is None
        snapshot = rc.monitor_tasks()
        assert frame.tasks == snapshot
        assert len(snapshot) == 1 and snapshot[0].state == 'running'
        assert rc.submission_progress(None) is None
        progress = rc.submission_progress(future)
        assert progress['phase'] == 'RUNNING'
        assert progress['tasks'][0]['state'] == 'running'
        progress['tasks'][0]['state'] = 'succeeded'
        assert rc.submission_progress(future)['tasks'][0]['state'] == 'running'
        rc.switch_context_pause_and_run()
        assert rc.submission_progress(future)['phase'] == 'PAUSED'
    finally:
        release.set()
        future.result(timeout=3)
    assert rc.submission_progress(future) is None
    assert rc.monitor_tasks() == () and snapshot[0].state == 'running'
    idle = rc.monitor_frame()
    assert not idle.is_busy and idle.run_id is None
    assert idle.last_run_result.run_id == frame.run_id
    assert frame.tasks[0].state == 'running'


def test_async_submission_reserves_before_worker_starts(execution) -> None:
    rc, _, app = execution
    entered, release = Event(), Event()
    # 占用单线程池，使两个提交都发生在真正执行开始前。
    blocker = rc._executor.submit(lambda: (entered.set(), release.wait(3)))
    assert entered.wait(3)
    try:
        assert rc.run_application_async('daily', 1, 'one_dragon')
        assert not rc.run_application_async('daily', 1, 'one_dragon')
        assert rc.is_busy
    finally:
        release.set()
        blocker.result(timeout=3)
    rc._executor.shutdown(wait=True)
    assert app.execute.call_count == 1
    assert not rc.is_busy


def test_stop_during_controller_initialization_prevents_execution(execution) -> None:
    rc, ctx, app = execution
    initializing, release = Event(), Event()

    def initialize() -> bool:
        initializing.set()
        assert release.wait(3)
        return True

    ctx.controller.init_before_context_run.side_effect = initialize
    with ThreadPoolExecutor(max_workers=1) as worker:
        future = worker.submit(rc.run_application, 'daily', 1, 'one_dragon')
        try:
            assert initializing.wait(3)
            assert rc.is_busy
            rc.stop_running()
        finally:
            release.set()
        result = future.result(timeout=3)
    assert result.finish_reason == RunFinishReason.STOPPED
    app.execute.assert_not_called()
    assert not rc.is_busy


@pytest.mark.parametrize('raises', [False, True])
def test_selected_instance_scope_is_restored(execution, raises: bool) -> None:
    rc, ctx, app = execution
    if raises:
        app.execute.side_effect = RuntimeError('failed')
    result = rc.run_application('daily', 2, 'one_dragon', single_instance=True)
    ctx.switch_instance.assert_called_once_with(2)
    assert ctx.one_dragon_config.set_temp_instance_indices.call_args_list[0].args == ([2],)
    assert ctx.one_dragon_config.set_temp_instance_indices.call_args_list[-1].args == ([9],)
    assert result.finish_reason == (RunFinishReason.FAILED if raises else RunFinishReason.COMPLETED)
    assert not rc.is_busy


def test_failed_initialization_emits_finished_and_releases(execution) -> None:
    rc, ctx, app = execution
    ctx.controller.init_before_context_run.return_value = False
    rc.event_bus = MagicMock()
    result = rc.run_application('daily', 1, 'one_dragon')
    assert result.finish_reason == RunFinishReason.NOT_STARTED
    assert not rc.is_busy
    app.execute.assert_not_called()
    assert any(call.args[0] == ApplicationRunContextStateEventEnum.FINISHED
               for call in rc.event_bus.dispatch_event.call_args_list)


def test_existing_state_is_not_overwritten_on_rejection(execution) -> None:
    rc, _, _ = execution
    rc._run_state = ApplicationRunContextStateEnum.PAUSE
    rc.current_app_id = 'existing'
    rc.current_instance_idx = 4
    rc.last_application_result = OperationResult(True, '旧任务已完成')
    rc._report_id = 'existing-report'
    result = rc.run_application('daily', 2, 'one_dragon')
    assert result.finish_reason == RunFinishReason.NOT_STARTED
    assert result.status == '已有任务正在运行或程序正在退出'
    assert result.report_id is None
    assert result.app_id == 'daily' and result.instance_idx == 2
    assert rc.current_app_id == 'existing'
    assert rc.current_instance_idx == 4
    assert rc._report_id == 'existing-report'
    assert rc.is_context_pause


def test_cancel_submitted_future_releases_reserved_execution(execution) -> None:
    rc, _, app = execution
    entered, release = Event(), Event()
    blocker = rc._executor.submit(lambda: (entered.set(), release.wait(3)))
    assert entered.wait(3)
    try:
        future = rc.submit_application('daily', 1, 'one_dragon')
        assert future.cancel()
        assert not rc.is_busy
        app.execute.assert_not_called()
    finally:
        release.set()
        blocker.result(timeout=3)


def test_legacy_start_can_restart_after_stop(execution) -> None:
    rc, _, _ = execution
    assert rc.start_running()
    rc.stop_running()
    assert rc.start_running()


def test_stop_cannot_be_overwritten_by_start_state_commit(execution) -> None:
    """停止恰好发生在取消检查后时，最终仍应保留停止状态。"""
    rc, _, _ = execution
    assert rc._claim_execution('daily', 1, 'one_dragon')
    checked, stopped = Event(), Event()
    original_is_set = rc._cancel_requested.is_set
    checks = 0

    def checked_cancel() -> bool:
        nonlocal checks
        checks += 1
        cancelled = original_is_set()
        if checks == 2:
            checked.set()
            # 有状态锁时 stop 等待本次提交；无锁时 stop 会在提交前被覆盖。
            stopped.wait(0.15)
        return cancelled

    rc._cancel_requested.is_set = checked_cancel

    def stop() -> None:
        assert checked.wait(3)
        rc.stop_running()
        stopped.set()

    with ThreadPoolExecutor(max_workers=2) as worker:
        stopping = worker.submit(stop)
        starting = worker.submit(rc._run_claimed_application, 'daily', 1, 'one_dragon', 60, False)
        starting.result(timeout=3)
        stopping.result(timeout=3)
    assert rc.is_context_stop
    assert rc.last_run_result.finish_reason == RunFinishReason.STOPPED
    assert original_is_set()


def test_stop_cannot_be_cleared_during_execution_reservation(execution) -> None:
    """运行权初始化和停止请求有确定先后，不能清掉已发出的停止。"""
    rc, _, _ = execution
    clearing, stopped = Event(), Event()
    original_clear = rc._cancel_requested.clear

    def clear_cancel() -> None:
        clearing.set()
        stopped.wait(0.15)
        original_clear()

    rc._cancel_requested.clear = clear_cancel

    def stop() -> None:
        assert clearing.wait(3)
        rc.stop_running()
        stopped.set()

    try:
        with ThreadPoolExecutor(max_workers=2) as worker:
            stopping = worker.submit(stop)
            claimed = worker.submit(rc._claim_execution, 'daily', 1, 'one_dragon')
            assert claimed.result(timeout=3)
            stopping.result(timeout=3)
        assert rc._cancel_requested.is_set()
        assert rc.last_run_result.finish_reason == RunFinishReason.STOPPED
    finally:
        rc._execution_lock.release()


def test_scope_snapshot_failure_releases_execution(execution) -> None:
    rc, ctx, app = execution
    type(ctx.one_dragon_config).temp_instance_indices = PropertyMock(
        side_effect=OSError('账号范围读取失败')
    )
    result = rc.run_application('daily', 1, 'one_dragon', single_instance=True)
    assert result.finish_reason == RunFinishReason.FAILED
    assert '账号范围读取失败' in result.status
    assert not rc.is_busy
    app.execute.assert_not_called()


def test_foreign_start_cannot_enter_reserved_initialization(execution) -> None:
    rc, _, app = execution
    entered, release = Event(), Event()
    blocker = rc._executor.submit(lambda: (entered.set(), release.wait(3)))
    assert entered.wait(3)
    try:
        future = rc.submit_application('daily', 1, 'one_dragon')
        assert rc.start_running() is False
        assert rc.is_context_stop
        assert rc.run_status_text == '准备中'
    finally:
        release.set()
        blocker.result(timeout=3)
    assert future.result(timeout=3).finish_reason == RunFinishReason.COMPLETED
    assert app.execute.call_count == 1


def test_initialization_and_stop_have_truthful_status(execution) -> None:
    rc, ctx, _ = execution
    entered, release = Event(), Event()

    def initialize() -> bool:
        entered.set()
        assert release.wait(3)
        return True

    ctx.controller.init_before_context_run.side_effect = initialize
    future = rc.submit_application('daily', 1, 'one_dragon')
    try:
        assert entered.wait(3)
        assert rc.run_status_text == '准备中'
        rc.stop_running()
        assert rc.run_status_text == '停止中'
    finally:
        release.set()
    assert future.result(timeout=3).finish_reason == RunFinishReason.STOPPED
    assert rc.run_status_text == '空闲'


def test_scope_restoration_failure_reports_cause(execution) -> None:
    rc, ctx, _ = execution

    def restore(indices: list[int]) -> None:
        if indices == [9]:
            assert rc.is_busy
            assert rc.run_status_text == '收尾中'
            raise OSError('账号范围恢复失败')

    ctx.one_dragon_config.set_temp_instance_indices.side_effect = restore
    result = rc.run_application('daily', 1, 'one_dragon', single_instance=True)
    assert result.finish_reason == RunFinishReason.FAILED
    assert '账号范围恢复失败' in result.status
    assert not rc.is_busy


def test_final_result_keeps_root_identity_and_own_operation_result(execution) -> None:
    rc, _, app = execution

    def execute() -> OperationResult:
        rc.current_app_id = 'group_child'
        rc.current_instance_idx = 2
        rc.stop_running()
        return OperationResult(True, '已退出执行循环')

    app.execute.side_effect = execute
    result = rc.run_application('daily', 1, 'one_dragon')
    assert result.finish_reason == RunFinishReason.STOPPED
    assert result.app_id == 'daily'
    assert result.instance_idx == 1
    assert result.run_id
    assert result.operation_result.status == '已退出执行循环'
    app.execute.side_effect = None
    rc.run_application('daily', 1, 'one_dragon')
    assert result.operation_result.status == '已退出执行循环'
    assert result.run_id != rc.last_run_result.run_id


def test_preparation_is_guarded_and_can_select_refreshed_instance(execution) -> None:
    rc, ctx, _ = execution
    prepared: list[bool] = []

    def prepare() -> int:
        prepared.append(rc.is_busy)
        ctx.current_instance_idx = 2
        return 2

    result = rc.run_application('daily', 1, 'one_dragon', prepare=prepare)
    assert result.finish_reason == RunFinishReason.COMPLETED
    assert result.instance_idx == 2
    assert prepared == [True]
    assert rc.start_running()
    rejected = rc.run_application('daily', 1, 'one_dragon', prepare=prepare)
    assert rejected.finish_reason == RunFinishReason.NOT_STARTED
    assert prepared == [True]


def test_operation_submission_uses_same_gate_and_finishes_normally(execution) -> None:
    rc, _, _ = execution
    entered, release = Event(), Event()
    op = MagicMock()

    def execute() -> OperationResult:
        entered.set()
        assert release.wait(3)
        return OperationResult(True, '操作完成')

    op.execute.side_effect = execute
    future = rc.submit_operation(lambda: op, 'open_game', 1, 'one_dragon')
    try:
        assert entered.wait(3)
        assert rc.submit_application('daily', 1, 'one_dragon') is None
        assert rc.is_context_running
    finally:
        release.set()
    result = future.result(timeout=3)
    assert result.finish_reason == RunFinishReason.COMPLETED
    assert result.operation_result.success
    assert rc.stop_generation == 0
    assert not rc.is_busy


def test_scheduled_submission_cannot_cross_a_new_stop_request(execution) -> None:
    rc, _, app = execution
    previous_generation = rc.stop_generation
    rc.stop_running()
    future = rc.submit_application('daily', 1, 'one_dragon', expected_stop_generation=previous_generation)
    assert future is None
    assert not rc.is_busy
    app.execute.assert_not_called()
    future = rc.submit_application('daily', 1, 'one_dragon', expected_stop_generation=rc.stop_generation)
    assert future.result(timeout=3).finish_reason == RunFinishReason.COMPLETED


def test_external_controls_keep_root_identity_and_reject_stale_requests(execution) -> None:
    """子任务可切换显示信息，外部控制仍只认实际持有运行权的根任务。"""
    rc, _, app = execution
    entered, release = Event(), Event()
    def execute() -> OperationResult:
        rc.current_app_id = 'child'
        rc.current_instance_idx = 2
        entered.set()
        assert release.wait(3)
        return OperationResult(True, '完成')
    app.execute.side_effect = execute
    future = rc.submit_application('daily', 1, 'one_dragon')
    try:
        assert entered.wait(3)
        root = rc.execution_snapshot()
        assert root['app_id'] == 'daily' and root['instance_idx'] == 1
        assert root['busy'] and root['run_id']
        assert not rc.control_execution(root['run_id'], 2, 'stop')
        assert not rc.control_execution('previous-run', 1, 'stop')
        assert rc.control_execution(root['run_id'], 1, 'pause')
        assert not rc.control_execution(root['run_id'], 1, 'pause')
        assert rc.control_execution(root['run_id'], 1, 'resume')
        assert not rc.control_execution(root['run_id'], 1, 'resume')
        assert rc.control_execution(root['run_id'], 1, 'stop')
    finally:
        release.set()
    assert future.result(timeout=3).finish_reason == RunFinishReason.STOPPED
    app.execute.side_effect = None
    assert rc.run_application('daily', 1, 'one_dragon').finish_reason == RunFinishReason.COMPLETED
    assert not rc.control_execution(root['run_id'], 1, 'stop')
    assert rc.stop_generation == 1


def test_monitor_skips_a_frame_when_another_thread_holds_state(execution) -> None:
    rc, _, _ = execution
    with ThreadPoolExecutor(max_workers=1) as worker, rc._state_lock:
        assert worker.submit(rc.monitor_tasks).result(timeout=2) is None
        assert worker.submit(rc.monitor_frame).result(timeout=2) is None
    assert rc.monitor_tasks() == ()
