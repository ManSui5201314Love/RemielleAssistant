"""定时配置和调度行为，不启动游戏或 Qt。"""
from concurrent.futures import Future
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from one_dragon.base.config.schedule_config import ScheduleConfig, ScheduleTask
from one_dragon.base.operation.application.schedule_service import ScheduleService


def task(task_id: str = "daily", **changes: object) -> ScheduleTask:
    """创建有效任务。"""
    return replace(ScheduleTask(id=task_id, name=task_id, instance_idx=1,
                                app_id="one_dragon", time="10:01"), **changes)


class Harness:
    """通过 Future 控制真实的调度生命周期。"""

    def __init__(self, path: Path, tasks: list[ScheduleTask]) -> None:
        self.now = datetime(2026, 12, 1, 10, 0, 30)
        self.busy = False
        self.started: list[str] = []
        self.futures: list[Future] = []
        self.config = ScheduleConfig(path=path)
        self.config.save_tasks(tasks)
        self.service = ScheduleService(self.config, self.launch,
                                       lambda: self.busy, lambda: self.now)

    def launch(self, item: ScheduleTask) -> Future:
        """只记录启动，不操控游戏。"""
        self.started.append(item.id)
        future: Future = Future()
        self.futures.append(future)
        return future

    def tick(self, value: str) -> None:
        """推进时钟并调度。"""
        self.now = datetime.fromisoformat(value)
        self.service.tick()


def test_config_roundtrip_is_detached_and_persists_crud(tmp_path: Path) -> None:
    config = ScheduleConfig(tmp_path / "schedule.yml")
    config.upsert(task())
    copy = config.tasks
    copy[0].name = "changed only in caller"
    copy[0].weekdays.clear()
    assert config.get_task("daily").name == "daily"
    assert len(config.get_task("daily").weekdays) == 7
    config.set_enabled("daily", False)
    restored = ScheduleConfig(config.file_path)
    assert restored.get_task("daily").enabled is False
    restored.remove("daily")
    assert ScheduleConfig(config.file_path).tasks == []


@pytest.mark.parametrize("content", ["tasks: [", "tasks: wrong", "- bad", "tasks:\n- id: bad"])
def test_corrupted_config_is_visible_and_never_overwritten(tmp_path: Path, content: str) -> None:
    path = tmp_path / "schedule.yml"
    path.write_text(content, encoding="utf-8")
    config = ScheduleConfig(path)
    assert config.load_error
    with pytest.raises(ValueError):
        config.upsert(task())
    assert path.read_text(encoding="utf-8") == content


@pytest.mark.parametrize("changes", [{"time": "25:00"}, {"repeat": "hourly"},
                                    {"weekdays": [True]}, {"instance_idx": -1},
                                    {"busy_policy": "stop"},
                                    {"repeat": "once", "date": "2026-02-30"}])
def test_invalid_task_rejected(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        task(**changes)


def test_startup_minute_skipped_then_due_slot_runs_only_once(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task(time="10:00"), task("next")])
    h.service.tick()
    assert h.started == []
    h.tick("2026-12-01T10:01:01")
    h.tick("2026-12-01T10:01:30")
    assert h.started == ["next"]
    assert ScheduleConfig(h.config.file_path).get_task("next").last_trigger_at


def test_sleep_misses_slots_and_once_expires_without_launch(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task(), task("once", repeat="once", date="2026-12-01")])
    h.tick("2026-12-01T10:03:00")
    assert h.started == []
    assert h.config.get_task("once").last_status == "expired"
    assert h.config.get_task("once").enabled is False


def test_busy_queue_fifo_deduplicates_and_waits_for_future(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task("first"), task("second")])
    h.busy = True
    h.tick("2026-12-01T10:01:00")
    assert h.service.pending_count == 2
    h.tick("2026-12-01T10:01:40")
    assert h.service.pending_count == 2
    h.busy = False
    h.tick("2026-12-01T10:02:00")
    assert h.started == ["first"]
    h.tick("2026-12-01T10:02:01")
    assert h.started == ["first"]
    h.futures[0].set_result(SimpleNamespace(finish_reason="COMPLETED"))
    h.tick("2026-12-01T10:02:02")
    assert h.started == ["first", "second"]
    assert h.config.get_task("first").last_status == "completed"


def test_skip_busy_records_explanation(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task(busy_policy="skip")])
    h.busy = True
    h.tick("2026-12-01T10:01:00")
    assert not h.started
    assert h.config.get_task("daily").last_status == "skipped"
    assert h.config.get_task("daily").last_message
    assert h.service.pending_count == 0


def test_once_consumed_when_queued_and_still_executes(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task(repeat="once", date="2026-12-01")])
    h.busy = True
    h.tick("2026-12-01T10:01:00")
    assert h.config.get_task("daily").enabled is False
    assert h.service.pending_count == 1
    h.busy = False
    h.tick("2026-12-01T10:02:00")
    assert h.started == ["daily"]


@pytest.mark.parametrize("change", ["disable", "edit", "remove"])
def test_config_changes_cancel_pending_task(tmp_path: Path, change: str) -> None:
    h = Harness(tmp_path / "schedule.yml", [task()])
    h.busy = True
    h.tick("2026-12-01T10:01:00")
    if change == "disable":
        h.config.set_enabled("daily", False)
    elif change == "edit":
        h.config.upsert(task(name="edited"))
    else:
        h.config.remove("daily")
    h.busy = False
    h.tick("2026-12-01T10:02:00")
    assert not h.started
    assert h.service.pending_count == 0


def test_manual_run_consumes_matching_slot_and_disallows_duplicate(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task()])
    h.now = datetime(2026, 12, 1, 10, 1, 1)
    assert h.service.run_now("daily") is True
    assert h.service.run_now("daily") is False
    h.service.tick()
    assert h.started == ["daily"]


def test_restart_and_clock_backwards_do_not_replay_claimed_slot(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task()])
    h.tick("2026-12-01T10:01:00")
    h.futures[0].set_result(SimpleNamespace(finish_reason="COMPLETED"))
    h.tick("2026-12-01T10:02:00")
    h.tick("2026-12-01T10:01:00")
    assert h.started == ["daily"]
    restarted = ScheduleService(ScheduleConfig(h.config.file_path), h.launch,
                                lambda: False, lambda: datetime(2026, 12, 1, 10, 0))
    restarted.tick(datetime(2026, 12, 1, 10, 1))
    assert h.started == ["daily"]


@pytest.mark.parametrize("reason,status", [("COMPLETED", "completed"), ("FAILED", "failed"),
                                          ("NOT_STARTED", "failed"), ("STOPPED", "cancelled")])
def test_future_run_result_is_recorded(tmp_path: Path, reason: str, status: str) -> None:
    h = Harness(tmp_path / "schedule.yml", [task()])
    h.service.run_now("daily")
    h.futures[0].set_result(SimpleNamespace(finish_reason=reason))
    h.service.tick()
    assert h.config.get_task("daily").last_status == status
    assert h.service.running_task_id is None


@pytest.mark.parametrize('reason, expected', [('NOT_STARTED', 'skipped'), ('FAILED', 'failed')])
def test_configuration_skip_is_recorded_and_next_queued_task_continues(tmp_path: Path, reason: str, expected: str) -> None:
    h = Harness(tmp_path / 'schedule.yml', [task('first'), task('second')])
    h.service.run_now('first')
    h.service.run_now('second')
    h.futures[0].set_result(SimpleNamespace(finish_reason=reason, status='尚未添加计划',
        operation_result=SimpleNamespace(data={'configuration_skipped': True})))
    h.service.tick()
    assert h.config.get_task('first').last_status == expected
    assert '尚未添加计划' in h.config.get_task('first').last_message
    assert h.started == ['first', 'second']


@pytest.mark.parametrize('success', [None, False])
def test_real_completed_wrapper_cannot_hide_unconfirmed_business_result(tmp_path: Path, success: bool | None) -> None:
    from one_dragon.base.operation.application.application_run_state import (
        ApplicationRunResult,
        RunFinishReason,
    )
    from one_dragon.base.operation.operation_base import OperationResult

    h = Harness(tmp_path / 'schedule.yml', [task('first'), task('second')])
    h.service.run_now('first')
    h.service.run_now('second')
    operation = OperationResult(success) if success is not None else None
    h.futures[0].set_result(ApplicationRunResult(
        RunFinishReason.COMPLETED, 'one_dragon', 1, 'one_dragon', operation_result=operation))
    h.service.tick()
    first = ScheduleConfig(h.config.file_path).get_task('first')
    assert first.last_status == 'failed' and '已完成' not in first.last_message
    assert h.started == ['first', 'second']


@pytest.mark.parametrize('states, expected', [
    (['disabled', 'skipped'], 'skipped'), (['disabled'], 'skipped'),
    (['skipped', 'succeeded'], 'partial'), (['blocked', 'succeeded'], 'partial'),
    (['failed', 'succeeded'], 'failed'), (['succeeded', 'disabled'], 'completed'),
])
def test_schedule_status_reflects_children(tmp_path: Path, states: list[str], expected: str) -> None:
    from one_dragon.base.operation.application.application_run_state import (
        ApplicationRunResult,
        RunFinishReason,
        TaskOutcome,
    )
    from one_dragon.base.operation.operation_base import OperationResult

    h = Harness(tmp_path / 'schedule.yml', [task()])
    h.service.run_now('daily')
    result = ApplicationRunResult(
        RunFinishReason.COMPLETED, 'one_dragon', 1, 'one_dragon', operation_result=OperationResult(True),
        task_results=tuple(TaskOutcome(str(i), 1, 'one_dragon', state, '') for i, state in enumerate(states)))
    h.futures[0].set_result(result)
    h.service.tick()
    assert result.outcome == expected
    assert result.finish_reason == RunFinishReason.COMPLETED
    assert h.config.get_task('daily').last_status == expected


def test_future_exception_and_cancellation_are_recorded(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task()])
    h.service.run_now("daily")
    h.futures[0].set_exception(RuntimeError("worker broken"))
    h.service.tick()
    assert h.config.get_task("daily").last_status == "failed"
    assert "worker broken" in h.config.get_task("daily").last_message
    h.service.run_now("daily")
    h.futures[1].cancel()
    h.service.tick()
    assert h.config.get_task("daily").last_status == "cancelled"


def test_claim_write_failure_prevents_launch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(tmp_path / "schedule.yml", [task()])
    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")
    monkeypatch.setattr(h.config, "save", fail)
    with pytest.raises(OSError, match="disk full"):
        h.tick("2026-12-01T10:01:00")
    assert h.started == []
    assert not h.config.get_task("daily").last_trigger_at


def test_cancel_pending_and_shutdown_never_launch_waiting_tasks(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task("one"), task("two")])
    h.busy = True
    h.tick("2026-12-01T10:01:00")
    assert h.service.cancel_pending("one") == 1
    assert h.config.get_task("one").last_status == "cancelled"
    h.service.shutdown()
    h.busy = False
    h.tick("2026-12-01T10:02:00")
    assert h.started == []
    assert h.service.run_now("one") is False


def test_next_run_respects_weekdays_once_and_consumed_occurrences() -> None:
    now = datetime(2026, 12, 1, 10, 2)  # 周二
    assert ScheduleService.next_run(task(repeat="weekly", weekdays=[1, 3]), now) == datetime(2026, 12, 2, 10, 1)
    assert ScheduleService.next_run(task(repeat="once", date="2026-12-01"), now) is None
    assert ScheduleService.next_run(task(repeat="once", date="2026-12-02"), now) == datetime(2026, 12, 2, 10, 1)
    assert ScheduleService.next_run(task(enabled=False), now) is None


def test_same_minute_skip_policy_respects_first_reservation(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task("first"), task("skip", busy_policy="skip")])
    h.tick("2026-12-01T10:01:00")
    assert h.started == ["first"]
    assert h.service.pending_count == 0
    assert h.config.get_task("skip").last_status == "skipped"


def test_failed_claim_can_retry_within_same_minute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(tmp_path / "schedule.yml", [task()])
    original_save = h.config.save
    def fail() -> None:
        raise OSError("disk full")
    monkeypatch.setattr(h.config, "save", fail)
    with pytest.raises(OSError):
        h.tick("2026-12-01T10:01:00")
    monkeypatch.setattr(h.config, "save", original_save)
    h.tick("2026-12-01T10:01:10")
    assert h.started == ["daily"]


def test_atomic_replace_failure_preserves_previous_file_and_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(tmp_path / "schedule.yml", [task()])
    path = Path(h.config.file_path)
    original = path.read_bytes()
    def fail(*args: object) -> None:
        raise OSError("replace denied")
    monkeypatch.setattr("one_dragon.base.config.schedule_config.os.replace", fail)
    with pytest.raises(OSError):
        h.config.upsert(task(name="new name"))
    assert path.read_bytes() == original
    assert h.config.get_task("daily").name == "daily"
    assert list(tmp_path.iterdir()) == [path]


def test_launch_exception_is_reported_and_does_not_block_following_task(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task("broken"), task("next")])
    def launch(item: ScheduleTask) -> Future:
        if item.id == "broken":
            raise RuntimeError("application removed")
        return h.launch(item)
    h.service = ScheduleService(h.config, launch, lambda: False, lambda: h.now)
    h.tick("2026-12-01T10:01:00")
    assert h.config.get_task("broken").last_status == "failed"
    assert "application removed" in h.config.get_task("broken").last_message
    assert h.started == ["next"]


def test_finished_future_still_waits_for_context_cleanup(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task("one"), task("two")])
    h.tick("2026-12-01T10:01:00")
    h.futures[0].set_result(SimpleNamespace(finish_reason="COMPLETED"))
    h.busy = True
    h.tick("2026-12-01T10:01:10")
    assert h.started == ["one"]
    assert h.service.pending_count == 1
    h.busy = False
    h.tick("2026-12-01T10:01:11")
    assert h.started == ["one", "two"]


def test_result_write_failure_retains_future_until_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(tmp_path / "schedule.yml", [task("one"), task("two")])
    h.tick("2026-12-01T10:01:00")
    h.futures[0].set_result(SimpleNamespace(finish_reason="COMPLETED"))
    original_save = h.config.save
    def fail() -> None:
        raise OSError("disk full")
    monkeypatch.setattr(h.config, "save", fail)
    with pytest.raises(OSError):
        h.tick("2026-12-01T10:01:10")
    assert h.service.running_task_id == "one"
    assert h.started == ["one"]
    monkeypatch.setattr(h.config, "save", original_save)
    h.tick("2026-12-01T10:01:11")
    assert h.config.get_task("one").last_status == "completed"
    assert h.started == ["one", "two"]


def test_manual_disabled_plan_runs_without_enabling_schedule(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task(enabled=False)])
    assert h.service.run_now("daily") is True
    assert h.config.get_task("daily").enabled is False
    assert h.started == ["daily"]


def test_weekly_plan_ignores_unselected_day(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task(repeat="weekly", weekdays=[1])])
    h.tick("2026-12-01T10:01:00")  # 周二
    assert not h.started
    h.tick("2026-12-07T10:01:00")  # 周一
    assert h.started == ["daily"]


def test_restart_marks_stale_running_and_queued_without_replaying(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task("running"), task("queued")])
    h.tick("2026-12-01T10:01:00")
    old_slots = {item.id: item.last_trigger_at for item in h.config.tasks}
    assert h.config.get_task("running").last_status == "running"
    assert h.config.get_task("queued").last_status == "queued"
    # 不调用旧服务 shutdown，模拟进程异常退出后重新从磁盘加载。
    restored = ScheduleConfig(h.config.file_path)
    restarted = ScheduleService(restored, h.launch, lambda: False,
                                lambda: datetime(2026, 12, 1, 10, 1, 20))
    restarted.tick()
    assert h.started == ["running"]
    assert restarted.pending_count == 0
    assert restarted.running_task_id is None
    persisted = ScheduleConfig(h.config.file_path)
    for item in persisted.tasks:
        assert item.last_status == "interrupted"
        assert "上次" in item.last_message
        assert item.last_trigger_at == old_slots[item.id]


def test_restart_recovery_write_failure_blocks_launch_until_recovered(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(tmp_path / "schedule.yml", [task("old"), task("new", time="10:02")])
    h.busy = True
    h.tick("2026-12-01T10:01:00")
    restored = ScheduleConfig(h.config.file_path)
    restarted = ScheduleService(restored, h.launch, lambda: False,
                                lambda: datetime(2026, 12, 1, 10, 1, 30))
    original_save = restored.save
    def fail() -> None:
        raise OSError("recovery denied")
    monkeypatch.setattr(restored, "save", fail)
    with pytest.raises(OSError, match="recovery denied"):
        restarted.tick(datetime(2026, 12, 1, 10, 2))
    assert h.started == []
    assert restored.get_task("old").last_status == "queued"
    monkeypatch.setattr(restored, "save", original_save)
    restarted.tick(datetime(2026, 12, 1, 10, 2, 10))
    assert restored.get_task("old").last_status == "interrupted"
    assert h.started == ["new"]


def test_run_now_recovers_old_status_before_starting(tmp_path: Path) -> None:
    h = Harness(tmp_path / "schedule.yml", [task("old"), task("new")])
    h.busy = True
    h.tick("2026-12-01T10:01:00")
    restored = ScheduleConfig(h.config.file_path)
    restarted = ScheduleService(restored, h.launch, lambda: False,
                                lambda: datetime(2026, 12, 1, 10, 2))
    assert restarted.run_now("new") is True
    assert restored.get_task("old").last_status == "interrupted"
    assert restored.get_task("new").last_status == "running"


def test_restart_recovery_never_overwrites_invalid_file(tmp_path: Path) -> None:
    path = tmp_path / "schedule.yml"
    path.write_text("tasks: [", encoding="utf-8")
    config = ScheduleConfig(path)
    launched: list[str] = []
    service = ScheduleService(config, lambda item: launched.append(item.id), lambda: False)
    with pytest.raises(ValueError):
        service.tick()
    assert path.read_text(encoding="utf-8") == "tasks: ["
    assert launched == []


def test_busy_admission_keeps_fifo_without_reporting_failure(tmp_path: Path) -> None:
    h = Harness(tmp_path / 'schedule.yml', [task('one'), task('two')])
    available = False

    def launch(item: ScheduleTask) -> Future | None:
        return h.launch(item) if available else None

    h.service = ScheduleService(h.config, launch, lambda: h.busy, lambda: h.now)
    h.tick('2026-12-01T10:01:00')
    assert h.started == []
    assert h.service.pending_count == 2
    assert h.config.get_task('one').last_status == 'queued'
    available = True
    h.tick('2026-12-01T10:01:01')
    assert h.started == ['one']
    h.futures[0].set_result(SimpleNamespace(finish_reason='COMPLETED'))
    h.tick('2026-12-01T10:01:02')
    assert h.started == ['one', 'two']


def test_busy_admission_honors_skip_policy(tmp_path: Path) -> None:
    h = Harness(tmp_path / 'schedule.yml', [task(busy_policy='skip')])
    h.service = ScheduleService(h.config, lambda _: None, lambda: False, lambda: h.now)
    h.tick('2026-12-01T10:01:00')
    assert h.config.get_task('daily').last_status == 'skipped'
    assert h.service.pending_count == 0


def test_active_plan_consumes_next_slot_without_duplicate_or_status_overwrite(tmp_path: Path) -> None:
    h = Harness(tmp_path / 'schedule.yml', [task()])
    h.tick('2026-12-01T10:01:00')
    h.tick('2026-12-02T10:01:00')
    assert h.started == ['daily']
    assert h.service.pending_count == 0
    assert h.config.get_task('daily').last_status == 'running'
    assert h.config.get_task('daily').last_trigger_at == '2026-12-02T10:01:00'
    h.futures[0].set_result(SimpleNamespace(finish_reason='COMPLETED'))
    h.tick('2026-12-02T10:01:10')
    assert h.config.get_task('daily').last_status == 'completed'
    assert h.started == ['daily']


def test_failed_launch_write_retries_result_without_launching_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(tmp_path / 'schedule.yml', [task()])
    attempts: list[str] = []

    def launch(item: ScheduleTask) -> Future:
        attempts.append(item.id)
        raise ValueError('目标不存在')

    h.service = ScheduleService(h.config, launch, lambda: False, lambda: h.now)
    save = h.config.save

    def fail_result_write() -> None:
        if h.config.data['tasks'][0]['last_status'] == 'failed':
            raise OSError('结果写入失败')
        save()

    monkeypatch.setattr(h.config, 'save', fail_result_write)
    with pytest.raises(OSError, match='结果写入失败'):
        h.tick('2026-12-01T10:01:00')
    assert h.service.pending_count == 1
    monkeypatch.setattr(h.config, 'save', save)
    h.tick('2026-12-01T10:01:01')
    assert attempts == ['daily']
    assert h.config.get_task('daily').last_status == 'failed'
    assert h.service.pending_count == 0
