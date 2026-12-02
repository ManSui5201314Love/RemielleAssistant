from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import MagicMock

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

    try:
        with ThreadPoolExecutor(max_workers=2) as worker:
            stopping = worker.submit(stop)
            starting = worker.submit(rc.start_running)
            starting.result(timeout=3)
            stopping.result(timeout=3)
        assert rc.is_context_stop
        assert rc.last_run_result.finish_reason == RunFinishReason.STOPPED
        assert original_is_set()
    finally:
        rc._execution_lock.release()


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
