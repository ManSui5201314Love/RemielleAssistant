"""只用人工波形和受控线程队列，不接触 Windows 真实音频设备。"""

from __future__ import annotations

from concurrent.futures import Future
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

import zzz_od.auto_battle.auto_battle_dodge_context as module
from zzz_od.auto_battle.auto_battle_dodge_context import (
    AudioRecorder,
    AudioTemplateEnum,
    AutoBattleDodgeContext,
)


class QueuedAudio:
    def __init__(self) -> None:
        self.pending: list[tuple[Future, Any, tuple]] = []

    def submit(self, fn: Any, *args: Any) -> Future:
        future = Future()
        self.pending.append((future, fn, args))
        return future

    def run_one(self) -> None:
        future, function, args = self.pending.pop(0)
        if future.set_running_or_notify_cancel():
            future.set_result(function(*args))


@pytest.fixture
def queue(monkeypatch: pytest.MonkeyPatch) -> QueuedAudio:
    executor = QueuedAudio()
    monkeypatch.setattr(module, '_dodge_check_executor', executor)
    return executor


def test_resume_during_process_read_does_not_fallback_or_end_the_new_recording(
    queue: QueuedAudio, monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = AudioRecorder()
    fallbacks: list[bool] = []

    def restart_during_read(*args: object) -> bool:
        recorder.stop_running()
        recorder.start_running_async()
        return False

    monkeypatch.setattr(recorder, '_record_process_loop', restart_during_read)
    monkeypatch.setattr(recorder, '_record_device_loop', lambda *args: fallbacks.append(True))
    recorder.start_running_async()
    queue.run_one()
    assert not fallbacks
    assert recorder.running
    assert len(queue.pending) == 1
    recorder.stop_running()
    queue.run_one()
    assert not recorder.running


def test_repeated_pause_keeps_only_one_audio_worker_and_no_old_samples(
    queue: QueuedAudio, monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = AudioRecorder()
    opened: list[bool] = []
    monkeypatch.setattr(recorder, '_record_process_loop', lambda *args: opened.append(True) or True)
    for _ in range(40):
        recorder.start_running_async()
        recorder._push_audio(np.ones(320))
        recorder.stop_running()
    assert len(queue.pending) == 1
    queue.run_one()
    assert not opened
    assert not recorder.get_latest_audio().any()


def test_failure_to_submit_does_not_prevent_later_start(
    queue: QueuedAudio, monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = AudioRecorder()

    def reject(*args: object) -> None:
        raise RuntimeError('队列正在关闭')

    with monkeypatch.context() as patch:
        patch.setattr(queue, 'submit', reject)
        with pytest.raises(RuntimeError, match='队列正在关闭'):
            recorder.start_running_async()
    assert not recorder.running
    recorder.start_running_async()
    assert recorder.running
    assert len(queue.pending) == 1


def test_repeated_video_frames_do_not_recalculate_identical_sound(
    queue: QueuedAudio, monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = AutoBattleDodgeContext(MagicMock())
    context._audio_template_fft = np.ones(1)
    context.start_context_async()
    readings: list[np.ndarray] = []

    def measure(samples: np.ndarray) -> np.ndarray:
        readings.append(samples)
        return np.zeros(3)

    monkeypatch.setattr(context, 'get_max_corr', measure)
    for index in range(10):
        if index in (1, 6):
            context._audio_recorder._push_audio(np.ones(320))
        assert context.check_dodge_audio(100 + index) is False
    assert [int(y.sum()) for y in readings] == [320, 640]


def test_match_does_not_clear_audio_that_arrives_during_fft(
    queue: QueuedAudio, monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = AutoBattleDodgeContext(MagicMock())
    context._audio_template_fft = np.ones(1)
    context.start_context_async()
    recorder = context._audio_recorder
    recorder._push_audio(np.ones(320))

    def correlate(samples: np.ndarray) -> np.ndarray:
        recorder._push_audio(np.full(320, .25))
        return np.array([.3, .01, .05])

    monkeypatch.setattr(context, 'get_max_corr', correlate)
    assert context.check_dodge_audio(100) is AudioTemplateEnum.NORMAL_DODGE
    observed = recorder.get_latest_audio()
    assert not observed[:-320].any()
    assert np.all(observed[-320:] == .25)


def test_late_audio_error_does_not_disable_or_warn_for_next_run(
    queue: QueuedAudio, monkeypatch: pytest.MonkeyPatch,
) -> None:
    warnings: list[RuntimeError] = []
    recorder = AudioRecorder(error_callback=warnings.append)

    def restart_on_error(*args: object) -> bool:
        recorder.stop_running()
        recorder.start_running_async()
        raise RuntimeError('旧设备读取失败')

    monkeypatch.setattr(recorder, '_record_process_loop', restart_on_error)
    recorder.start_running_async()
    queue.run_one()
    assert recorder.running
    assert not warnings
    assert len(queue.pending) == 1


def test_audio_template_loading_is_shared_reports_failure_and_retries(queue: QueuedAudio) -> None:
    ctx = MagicMock()
    dodge = AutoBattleDodgeContext(ctx)
    dodge.init_battle_dodge_context()
    dodge.init_battle_dodge_context()
    assert len(queue.pending) == 1
    worker, _, _ = queue.pending.pop()
    worker.set_exception(FileNotFoundError('template_2.wav'))
    ctx.dispatch_event.assert_called_once()
    dodge.init_battle_dodge_context()
    assert len(queue.pending) == 1
    dodge._audio_template_fft = np.ones(1)
    queue.pending.pop()[0].set_result(None)
    dodge.init_battle_dodge_context()
    assert not queue.pending


def test_shutdown_stops_recording_before_closing_executor(queue: QueuedAudio, monkeypatch: pytest.MonkeyPatch) -> None:
    dodge = AutoBattleDodgeContext(MagicMock())
    dodge.start_context_async()
    observed: list[bool] = []
    monkeypatch.setattr(queue, 'shutdown', lambda **kwargs: observed.append(dodge._audio_recorder.running), raising=False)
    dodge.after_app_shutdown()
    assert observed == [False]
