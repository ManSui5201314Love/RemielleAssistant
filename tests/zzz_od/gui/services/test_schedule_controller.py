"""定时 Qt 宿主只使用假运行上下文，不加载或操作游戏。"""

from __future__ import annotations

import os
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from typing import Any

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication

from one_dragon.base.config.schedule_config import ScheduleConfig, ScheduleTask
from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunResult,
    RunFinishReason,
)
from one_dragon.base.operation.context_event_bus import ContextEventItem
from zzz_od.gui.services import schedule_controller as module


class FakeEventBus:
    """记录监听并允许从任意线程下发事件。"""

    def __init__(self, owner: FakeRunContext) -> None:
        self.listeners: list[Any] = []
        self.owner = owner

    def listen_event(self, event_id: str, callback: Any) -> None:
        self.listeners.append(callback)

    def unlisten_event(self, event_id: str, callback: Any) -> None:
        self.listeners.remove(callback)

    def emit(self, reason: RunFinishReason) -> None:
        if reason == RunFinishReason.STOPPED:
            self.owner.stop_generation += 1
        result = ApplicationRunResult(reason, 'daily', 1, 'one_dragon')
        for callback in tuple(self.listeners):
            callback(ContextEventItem('stop', result))


class FakeRunContext:
    """提交仅返回 Future，绝不运行真实应用。"""

    def __init__(self) -> None:
        self.event_bus = FakeEventBus(self)
        self.is_busy = False
        self.calls: list[tuple[str, int, str, bool]] = []
        self.future: Future[Any] | None = Future()
        self.stop_count = 0
        self.stop_generation = 0
        self.pause_count = 0
        self.run_status_text = '空闲'

    def is_app_registered(self, app_id: str) -> bool:
        return app_id in ('daily', 'internal', 'one_dragon')

    def is_app_standalone_available(self, app_id: str) -> bool:
        return app_id == 'daily'

    def submit_application(self, app_id: str, instance_idx: int, group_id: str, *, single_instance: bool, expected_stop_generation: int | None = None) -> Future[Any] | None:
        if expected_stop_generation != self.stop_generation:
            return None
        self.calls.append((app_id, instance_idx, group_id, single_instance))
        return self.future

    def stop_running(self) -> None:
        self.stop_count += 1
        self.stop_generation += 1

    def switch_context_pause_and_run(self) -> None:
        self.pause_count += 1


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """每例独立临时 YAML 和游戏路径，并清理 Qt 定时器。"""
    app = QApplication.instance() or QApplication([])
    game = tmp_path / 'game.exe'
    game.touch()
    paths = {1: str(game), 2: str(game)}
    monkeypatch.setattr(module, 'GameAccountConfig', lambda instance_idx: SimpleNamespace(game_path=paths.get(instance_idx, '')))
    ctx = SimpleNamespace(
        ready_for_application=True,
        run_context=FakeRunContext(),
        one_dragon_config=SimpleNamespace(instance_list=[SimpleNamespace(idx=1), SimpleNamespace(idx=2)]),
        app_group_manager=SimpleNamespace(get_group_list=lambda idx: ['one_dragon']),
    )
    config = ScheduleConfig(tmp_path / 'schedule.yml')
    controller = module.ScheduleController(ctx, config=config)
    yield SimpleNamespace(app=app, ctx=ctx, config=config, controller=controller, paths=paths)
    controller.shutdown()
    app.processEvents()


def task(task_id: str = 'a', **changes: Any) -> ScheduleTask:
    """构造隔离的已有应用计划。"""
    return ScheduleTask(id=task_id, name=task_id, instance_idx=1, app_id='daily', **changes)


def test_home_summary_only_shows_selected_account_and_its_queue(host: Any) -> None:
    controller = host.controller
    controller.upsert(task('first', time='11:00'))
    controller.upsert(ScheduleTask(id='second', name='second', time='10:00', instance_idx=2, app_id='daily'))
    host.ctx.run_context.is_busy = True
    controller.run_now('second')
    host.ctx.current_instance_idx = 1
    first = controller.overview_summary()
    assert first['next_name'] == 'first' and first['enabled_count'] == 1 and first['pending_count'] == 0
    host.ctx.current_instance_idx = 2
    second = controller.overview_summary()
    assert second['next_name'] == 'second' and second['enabled_count'] == 1 and second['pending_count'] == 1


def test_idle_schedule_tick_does_not_copy_all_plans(host: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import PropertyMock
    controller = host.controller
    controller.upsert(task())
    reader = PropertyMock(side_effect=AssertionError('不应每秒复制所有计划'))
    with monkeypatch.context() as patch:
        patch.setattr(type(controller.service), 'tasks', reader)
        controller._notify_changed()
    reader.assert_not_called()


def test_crud_and_summary(host: Any) -> None:
    controller = host.controller
    assert controller.upsert(task())
    summary = controller.overview_summary()
    assert set(summary) == {'next_run', 'next_name', 'enabled_count', 'pending_count'}
    assert isinstance(summary['next_run'], datetime)
    assert summary['next_name'] == 'a'
    assert summary['enabled_count'] == 1
    assert controller.set_enabled('a', False)
    assert controller.overview_summary()['next_run'] is None
    assert controller.remove('a')
    assert not controller.service.tasks


def test_submit_uses_target_instance_and_single_instance(host: Any) -> None:
    assert host.controller.upsert(ScheduleTask('a', 'a', 2, 'one_dragon'))
    assert host.controller.run_now('a')
    assert host.ctx.run_context.calls == [('one_dragon', 2, 'one_dragon', True)]


def test_uninitialized_queue_drains_only_when_ready(host: Any) -> None:
    host.ctx.ready_for_application = False
    controller = host.controller
    controller.upsert(task())
    assert controller.run_now('a')
    assert controller.service.pending_count == 1
    assert not host.ctx.run_context.calls
    host.ctx.ready_for_application = True
    controller._tick()
    assert host.ctx.run_context.calls


@pytest.mark.parametrize('change, expected', [
    ({'instance_idx': 99}, '账号'),
    ({'app_id': 'missing'}, '应用'),
    ({'app_id': 'internal'}, '应用'),
    ({'group_id': 'invented'}, '应用组'),
])
def test_invalid_target_never_submits(host: Any, change: dict[str, Any], expected: str) -> None:
    value = task()
    for key, item in change.items():
        setattr(value, key, item)
    controller = host.controller
    spy = QSignalSpy(controller.error)
    controller.upsert(value)
    controller.run_now('a')
    assert not host.ctx.run_context.calls
    assert expected in controller.error_message
    assert spy.count() == 1
    assert host.config.get_task('a').last_status == 'failed'


def test_target_game_path_does_not_use_current_account(host: Any) -> None:
    host.paths[2] = ''
    controller = host.controller
    controller.upsert(ScheduleTask('a', 'a', 2, 'daily'))
    controller.run_now('a')
    assert not host.ctx.run_context.calls
    assert '游戏路径' in controller.error_message


def test_none_submission_remains_queued_until_admitted(host: Any) -> None:
    host.ctx.run_context.future = None
    host.controller.upsert(task())
    host.controller.run_now('a')
    assert host.controller.error_message == ''
    assert host.config.get_task('a').last_status == 'queued'
    assert host.controller.service.pending_count == 1
    host.ctx.run_context.future = Future()
    host.controller._tick()
    assert host.config.get_task('a').last_status == 'running'
    assert host.controller.service.pending_count == 0


def test_future_result_is_collected_by_qt_tick(host: Any) -> None:
    from one_dragon.base.operation.operation_base import OperationResult

    host.controller.upsert(task())
    host.controller.run_now('a')
    host.ctx.run_context.future.set_result(ApplicationRunResult(
        RunFinishReason.COMPLETED, 'daily', 1, 'one_dragon', operation_result=OperationResult(True)))
    assert host.config.get_task('a').last_status == 'running'
    host.controller._tick()
    assert host.config.get_task('a').last_status == 'completed'


def test_only_stopped_event_cancels_queue_and_crosses_qt_thread(host: Any) -> None:
    host.ctx.run_context.is_busy = True
    host.controller.upsert(task())
    host.controller.run_now('a')
    host.ctx.run_context.event_bus.emit(RunFinishReason.COMPLETED)
    host.app.processEvents()
    assert host.controller.service.pending_count == 1
    worker = Thread(target=host.ctx.run_context.event_bus.emit, args=(RunFinishReason.STOPPED,))
    worker.start()
    worker.join()
    assert host.controller.service.pending_count == 1
    host.app.processEvents()
    assert host.controller.service.pending_count == 0


def test_stop_generation_cancels_queue_before_delayed_event_arrives(host: Any) -> None:
    host.ctx.run_context.is_busy = True
    host.controller.upsert(task())
    host.controller.run_now('a')
    # 核心已经停止并退出，但事件总线尚未把 STOP 回调交给 Qt。
    host.ctx.run_context.stop_generation += 1
    host.ctx.run_context.is_busy = False
    host.controller._tick()
    assert host.ctx.run_context.calls == []
    assert host.config.get_task('a').last_status == 'cancelled'


def test_late_stop_event_does_not_cancel_new_user_request(host: Any) -> None:
    host.ctx.run_context.is_busy = True
    host.controller.upsert(task('old'))
    host.controller.upsert(task('new'))
    host.controller.run_now('old')
    host.ctx.run_context.event_bus.emit(RunFinishReason.STOPPED)
    # 下一次用户操作先同步停止序号，然后建立新请求；STOP 信号还在 Qt 队列。
    assert host.controller.run_now('new')
    assert host.config.get_task('old').last_status == 'cancelled'
    host.app.processEvents()
    assert host.config.get_task('new').last_status == 'queued'
    assert host.controller.service.pending_count == 1


def test_stop_and_pause_controls(host: Any) -> None:
    host.ctx.run_context.is_busy = True
    host.controller.upsert(task())
    host.controller.run_now('a')
    host.controller.stop_all()
    assert host.controller.service.pending_count == 0
    assert host.ctx.run_context.stop_count == 1
    host.controller.toggle_pause()
    assert host.ctx.run_context.pause_count == 1


def test_tick_does_not_emit_changed_without_state_change(host: Any) -> None:
    host.controller._tick()
    spy = QSignalSpy(host.controller.changed)
    host.controller._tick()
    host.controller._tick()
    assert spy.count() == 0


def test_save_failure_reported_without_submit(host: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    host.controller.upsert(task())
    def fail() -> None:
        raise OSError('磁盘写入失败')
    monkeypatch.setattr(host.config, 'save', fail)
    assert not host.controller.run_now('a')
    assert '磁盘写入失败' in host.controller.error_message
    assert not host.ctx.run_context.calls


def test_reload_external_changes_and_rejects_bad_file(host: Any) -> None:
    host.controller.upsert(task())
    external = ScheduleConfig(host.config.file_path)
    external.upsert(task('b'))
    assert host.controller.reload()
    assert [item.id for item in host.controller.service.tasks] == ['a', 'b']
    path = Path(host.config.file_path)
    path.write_text('tasks: [ broken', encoding='utf-8')
    assert not host.controller.reload()
    assert str(path) in host.controller.error_message
    assert ScheduleConfig(path).load_error in host.controller.error_message
    assert not host.controller.upsert(task('c'))
    assert path.read_text(encoding='utf-8') == 'tasks: [ broken'
    path.write_text('version: 1\ntasks: []\n', encoding='utf-8')
    assert host.controller.reload()
    assert not host.controller.service.tasks


def test_reload_refuses_running_or_queued_requests(host: Any) -> None:
    host.controller.upsert(task())
    host.ctx.ready_for_application = False
    host.controller.run_now('a')
    assert not host.controller.reload()
    host.controller.cancel_pending()
    host.ctx.ready_for_application = True
    host.controller.run_now('a')
    assert not host.controller.reload()


def test_initial_corruption_is_visible_and_not_overwritten(host: Any) -> None:
    path = Path(host.config.file_path)
    path.write_text('tasks: [ broken', encoding='utf-8')
    controller = module.ScheduleController(host.ctx, config=ScheduleConfig(path))
    try:
        assert str(path) in controller.error_message
        assert not controller.upsert(task())
        assert path.read_text(encoding='utf-8') == 'tasks: [ broken'
    finally:
        controller.shutdown()


def test_shutdown_stops_timer_listener_queue_and_current_run(host: Any) -> None:
    host.ctx.run_context.is_busy = True
    host.controller.upsert(task())
    host.controller.run_now('a')
    host.controller.shutdown()
    assert not host.controller._timer.isActive()
    assert not host.ctx.run_context.event_bus.listeners
    assert host.controller.service.pending_count == 0
    assert host.ctx.run_context.stop_count == 1
    host.controller.shutdown()
    assert host.ctx.run_context.stop_count == 1


def test_failed_stop_cancellation_is_retried_before_any_launch(host: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    host.ctx.run_context.is_busy = True
    host.controller.upsert(task())
    host.controller.run_now('a')
    original = host.config.save
    def fail() -> None:
        raise OSError('停止时写入失败')
    monkeypatch.setattr(host.config, 'save', fail)
    host.controller.stop_all()
    assert host.ctx.run_context.stop_count == 1
    monkeypatch.setattr(host.config, 'save', original)
    host.ctx.run_context.is_busy = False
    host.controller._tick()
    assert not host.ctx.run_context.calls
    assert host.controller.service.pending_count == 0


def test_chat_selection_respects_queue_and_never_creates_a_saved_schedule(host):
    from unittest.mock import Mock

    from one_dragon.base.operation.application.application_selection import (
        ApplicationSelection,
    )

    ctx = host.ctx
    ctx.current_instance_idx = 1
    rc = ctx.run_context
    rc.submit_selection = Mock(return_value=rc.future)
    selection = ApplicationSelection(1, ('daily',))
    ctx.current_instance_idx = 2
    with pytest.raises(ValueError, match='账号'):
        host.controller.submit_plan(selection, 0)
    ctx.current_instance_idx = 1
    rc.is_busy = True
    with pytest.raises(ValueError, match='忙|运行'):
        host.controller.submit_plan(selection, 0)
    rc.is_busy = False
    rc.submit_selection.assert_not_called()
    assert host.controller.submit_plan(selection, 0) is rc.future
    with pytest.raises(ValueError, match='忙|运行'):
        host.controller.submit_plan(selection, 0)
    rc.submit_selection.assert_called_once_with(selection, expected_stop_generation=0)
    assert not host.controller.service.tasks and not host.controller.service.pending_count
    rc.future.set_result(ApplicationRunResult(RunFinishReason.COMPLETED, 'one_dragon', 1, 'one_dragon'))
    rc.stop_generation += 1
    with pytest.raises(ValueError, match='停止'):
        host.controller.submit_plan(selection, 0)
