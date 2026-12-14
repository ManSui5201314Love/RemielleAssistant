"""慢识别时不堆积历史帧，快识别与 GPU 路由继续独立工作。"""
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from unittest.mock import MagicMock

import numpy as np
import pytest

import zzz_od.auto_battle.auto_battle_context as battle_module
from zzz_od.auto_battle.auto_battle_context import AutoBattleContext


class PendingExecutor:
    def __init__(self):
        self.calls = []

    def submit(self, function, *args, session=None):
        future = Future()
        self.calls.append((function, args, future))
        return future


@pytest.fixture
def battle(monkeypatch):
    cpu = PendingExecutor()
    gpu = PendingExecutor()
    monkeypatch.setattr(battle_module, '_battle_state_check_executor', cpu)
    monkeypatch.setattr(battle_module.gpu_executor, 'submit', gpu.submit)
    ctx = MagicMock()
    ctx.project_config.screen_standard_width = 1920
    ctx.model_config.flash_classifier_gpu = False
    ctx.model_config.ocr_use_gpu = False
    context = AutoBattleContext(ctx)
    context.area_btn_normal = None
    context.area_btn_ultimate = None
    context.is_normal_attack_btn_available = MagicMock(return_value=True)
    context.check_btn_ban = MagicMock(return_value={})
    context.dodge_context = MagicMock()
    context.agent_context = MagicMock()
    context.target_context = MagicMock()
    return context, cpu, gpu


def test_slow_checks_do_not_queue_each_incoming_frame(battle):
    context, cpu, _ = battle
    screen = np.zeros((2, 2, 3), dtype=np.uint8)
    for timestamp in range(100, 120):
        assert context.check_battle_state(screen, float(timestamp))

    assert len(cpu.calls) == 6
    audio, flash = cpu.calls[:2]
    assert flash[1][-1] is audio[2]
    # 原先每帧仍会即时检查按钮，保持格挡/禁用状态的响应。
    assert context.is_normal_attack_btn_available.call_count == 20
    assert context.check_btn_ban.call_count == 20


def test_completed_checks_resume_with_latest_frame_while_slow_target_stays_bounded(battle):
    context, cpu, _ = battle
    context.check_battle_state('first frame', 100.0)
    for function, _, future in cpu.calls:
        if function != context.target_context.run_all_checks:
            future.set_result(None)

    context.check_battle_state('latest frame', 110.0)

    assert len(cpu.calls) == 11
    targets = [call for call in cpu.calls if call[0] == context.target_context.run_all_checks]
    assert len(targets) == 1
    latest = cpu.calls[6:]
    assert latest[0][1] == (110.0,)
    assert all(call[1][:2] == ('latest frame', 110.0) for call in latest[1:])
    assert latest[1][1][-1] is latest[0][2]


def test_dodge_audio_and_flash_always_keep_same_frame(battle):
    context, cpu, _ = battle
    context.check_battle_state('first frame', 100.0)
    # 画面命中闪光时可能先于声音检查完成，两者均完成前不可混入另一帧。
    cpu.calls[1][2].set_result(True)
    context.check_battle_state('second frame', 101.0)

    assert len(cpu.calls) == 6


def test_gpu_recognition_keeps_gpu_executor_and_is_bounded(battle):
    context, cpu, gpu = battle
    context.ctx.model_config.flash_classifier_gpu = True
    context.ctx.model_config.ocr_use_gpu = True
    for timestamp in range(100, 120):
        context.check_battle_state('frame', float(timestamp), check_distance=True)

    assert len(cpu.calls) == 5
    assert [call[0] for call in gpu.calls] == [
        context.dodge_context.check_dodge_flash, context._check_distance_with_lock,
    ]


def test_failure_is_reported_once_and_next_frame_can_retry(battle, monkeypatch):
    context, cpu, _ = battle
    error_log = MagicMock()
    monkeypatch.setattr(battle_module.thread_utils.log, 'error', error_log)
    for timestamp in range(100, 120):
        context.check_battle_state('frame', float(timestamp))

    target = next(call for call in cpu.calls if call[0] == context.target_context.run_all_checks)
    target[2].set_exception(ValueError('recognition failed'))
    assert error_log.call_count == 1

    context.check_battle_state('new frame', 120.0)
    assert len(cpu.calls) == 7
    assert cpu.calls[-1][0] == context.target_context.run_all_checks


def test_chain_and_battle_end_checks_are_bounded_too(battle):
    context, cpu, gpu = battle
    context.is_normal_attack_btn_available.return_value = False
    context.ctx.model_config.ocr_use_gpu = True
    for timestamp in range(100, 120):
        assert not context.check_battle_state(
            'result frame', float(timestamp), check_battle_end_defense_result=True,
        )

    assert len(cpu.calls) == 1
    assert cpu.calls[0][0] == context.check_chain_attack
    assert len(gpu.calls) == 1
    assert gpu.calls[0][0] == context._check_battle_end
    assert gpu.calls[0][1][-3:] == (False, False, True)


def test_sync_waits_for_previous_then_submits_current_frame(battle):
    context, _, _ = battle
    waiting = threading.Event()

    class ObservedFuture(Future):
        def result(self, timeout=None):
            waiting.set()
            return super().result(timeout)

    previous = ObservedFuture()
    current = Future()
    current.set_result('current frame')
    submit_current = MagicMock(return_value=[current])
    context._schedule_state_checks('test', lambda: [previous], sync=False)

    with ThreadPoolExecutor(max_workers=1) as worker:
        result = worker.submit(context._schedule_state_checks, 'test', submit_current, True)
        try:
            assert waiting.wait(2)
            submit_current.assert_not_called()
        finally:
            previous.set_result('previous frame')
        assert result.result(timeout=2) == [current]

    submit_current.assert_called_once()


def test_stop_before_controller_initialization_still_stops_audio(battle):
    context, _, _ = battle
    context.ctx.controller = None

    context.stop_auto_battle()

    context.dodge_context.stop_context.assert_called_once()
    assert context.ctx.controller is None


def test_stop_with_initialized_controller_releases_existing_buttons(battle):
    context, _, _ = battle

    context.stop_auto_battle()

    context.dodge_context.stop_context.assert_called_once()
    for name in (
        'dodge', 'normal_attack', 'special_attack', 'move_w', 'move_s', 'move_a', 'move_d',
        'switch_next', 'switch_prev', 'switch_backup', 'lock', 'ultimate',
        'chain_cancel', 'chain_left', 'chain_right',
    ):
        getattr(context.ctx.controller, name).assert_called_once_with(
            press=False, press_time=None, release=True,
        )
