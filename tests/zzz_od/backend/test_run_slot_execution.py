"""后端适配器复用真实运行权，游戏控制器和具体操作使用内存替身。"""

from collections.abc import Iterator
from threading import Event
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunContext,
)
from one_dragon.base.operation.operation_base import OperationResult
from zzz_od.backend.backend_context import RunSlot


@pytest.fixture
def host() -> Iterator[tuple[SimpleNamespace, RunSlot, MagicMock]]:
    ctx = SimpleNamespace(
        ready_for_application=True, current_instance_idx=1,
        controller=SimpleNamespace(init_before_context_run=lambda: True),
        one_dragon_config=SimpleNamespace(temp_instance_indices=None),
    )
    ctx.run_context = ApplicationRunContext(ctx)
    app = MagicMock()
    app.execute.return_value = OperationResult(True, '本次结果')
    ctx.run_context.registry_application(SimpleNamespace(
        app_id='daily', app_name='日常', default_group=False, internal_app=False,
        create_application=lambda **_kwargs: app,
    ))
    slot = RunSlot(ctx)
    yield ctx, slot, app
    ctx.run_context.after_app_shutdown()


def test_rejected_backend_request_does_not_refresh_other_run(host) -> None:
    ctx, slot, _ = host
    assert ctx.run_context.start_running()
    refreshed: list[str] = []
    accepted, future = slot._start(
        'http', app_id='daily', instance_idx=1, group_id='one_dragon',
        refresh_config=lambda: refreshed.append('刷新'),
    )
    # 拒绝必须发生在返回启动摘要之前，且没有修改其他任务的账号或配置。
    assert accepted is False
    assert future is None
    assert refreshed == []
    assert ctx.run_context.is_context_running
    assert slot.has_history() is False


def test_backend_reserves_before_refresh_and_uses_refreshed_account(host) -> None:
    ctx, slot, _ = host
    entered, release = Event(), Event()

    def refresh() -> None:
        assert ctx.run_context.is_busy
        entered.set()
        assert release.wait(3)
        ctx.current_instance_idx = 2

    accepted, future = slot._start(
        'http', app_id='daily', instance_idx=1, group_id='one_dragon', refresh_config=refresh,
    )
    try:
        assert accepted
        assert entered.wait(3)
        assert ctx.run_context.submit_application('daily', 1, 'one_dragon') is None
        assert ctx.run_context.start_running() is False
    finally:
        release.set()
    result = future.result(timeout=3)
    assert result.success
    assert ctx.run_context.last_run_result.instance_idx == 2
    assert slot._query_status().state == 'success'


def test_operation_normal_finish_does_not_emit_user_stop(host) -> None:
    ctx, slot, _ = host
    op = SimpleNamespace(op_name='打开游戏', execute=lambda: OperationResult(True, '已打开'))
    accepted, future = slot._start('mcp', op_factory=lambda _: op, display_name='open_game')
    assert accepted
    assert future.result(timeout=3).success
    assert ctx.run_context.last_run_result.finish_reason == 'COMPLETED'
    assert ctx.run_context.stop_generation == 0
    assert slot._query_status().state == 'success'


def test_user_stop_wins_over_operation_success(host) -> None:
    ctx, slot, _ = host
    entered, release = Event(), Event()

    def execute() -> OperationResult:
        entered.set()
        assert release.wait(3)
        return OperationResult(True, '退出完成')

    op = SimpleNamespace(op_name='测试操作', execute=execute)
    _, future = slot._start('http', op_factory=lambda _: op)
    try:
        assert entered.wait(3)
        assert slot._stop() == (True, 'http')
        assert ctx.run_context.is_busy
        assert slot._query_status().state == 'running'
    finally:
        release.set()
    assert future.result(timeout=3).success is False
    assert slot._query_status().state == 'stopped'


def test_preparation_exception_is_terminal_and_allows_next_run(host) -> None:
    ctx, slot, _ = host

    def refresh() -> None:
        raise OSError('配置损坏')

    accepted, future = slot._start(
        'http', app_id='daily', instance_idx=1, group_id='one_dragon', refresh_config=refresh,
    )
    assert accepted
    result = future.result(timeout=3)
    assert not result.success
    assert '配置损坏' in result.status
    assert slot._query_status().state == 'failed'
    assert not ctx.run_context.is_busy
    accepted, next_future = slot._start('http', app_id='daily', instance_idx=1, group_id='one_dragon')
    assert accepted
    assert next_future.result(timeout=3).success
