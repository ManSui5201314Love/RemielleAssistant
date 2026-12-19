"""战斗暂停、换场和慢识别的离线回归，不连接游戏窗口。"""

from __future__ import annotations

from concurrent.futures import Future
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

import zzz_od.auto_battle.auto_battle_context as module
from one_dragon.base.matcher.match_result import MatchResult
from one_dragon.base.screen.screen_utils import FindAreaResultEnum
from zzz_od.auto_battle.auto_battle_context import AutoBattleContext
from zzz_od.auto_battle.auto_battle_dodge_context import YoloStateEventEnum


class DelayedChecks:
    """手动放行指定检测，复现线程晚到，无需等待耗时模型。"""

    def __init__(self) -> None:
        self.jobs: list[tuple[Any, tuple, dict, Future]] = []

    def submit(self, function: Any, *args: Any, **kwargs: Any) -> Future:
        future = Future()
        self.jobs.append((function, args, kwargs, future))
        return future

    def finish(self, name: str) -> None:
        job = next(job for job in self.jobs if getattr(job[0], '__name__', '') == name)
        self.jobs.remove(job)
        function, args, kwargs, future = job
        if future.set_running_or_notify_cancel():
            future.set_result(function(*args, **kwargs))


@pytest.fixture
def battle(monkeypatch: pytest.MonkeyPatch) -> tuple[AutoBattleContext, DelayedChecks]:
    ctx = MagicMock()
    ctx.controller = None
    ctx.model_config.ocr_use_gpu = False
    ctx.model_config.flash_classifier_gpu = False
    ctx.project_config.screen_standard_width = 1920
    battle = AutoBattleContext(ctx)
    ctx.auto_battle_context = battle
    battle.area_btn_normal = battle.area_btn_ultimate = None
    battle._check_distance_area = SimpleNamespace(rect=None)
    monkeypatch.setattr(battle, 'is_normal_attack_btn_available', lambda screen: bool(screen))
    monkeypatch.setattr(battle, 'check_btn_ban', lambda *args, **kwargs: {})
    monkeypatch.setattr(battle.dodge_context, 'init_battle_dodge_context', lambda: None)
    checks = DelayedChecks()
    monkeypatch.setattr(module, '_battle_state_check_executor', checks)
    return battle, checks


@pytest.mark.parametrize(('previous', 'expected'), [(None, 12.5), (29.0, 31.0)])
def test_saved_distance_is_the_selected_target_not_the_last_ocr_word(
    battle: tuple[AutoBattleContext, DelayedChecks], previous: float | None, expected: float,
) -> None:
    context, _ = battle
    context.ctx.ocr_service.get_ocr_result_list.return_value = [
        MatchResult(1, 950, 40, 20, 10, data='12.5m'),
        MatchResult(1, 250, 40, 20, 10, data='31m'),
        MatchResult(1, 600, 40, 20, 10, data='86m'),
    ]
    match = context.check_battle_distance(np.zeros((1, 1, 3)), previous)
    assert match.data == expected
    assert context.last_check_distance == expected
    assert (context.with_distance_times, context.without_distance_times) == (1, 0)


def test_paused_result_cannot_finish_the_next_fight(
    battle: tuple[AutoBattleContext, DelayedChecks], monkeypatch: pytest.MonkeyPatch,
) -> None:
    context, checks = battle
    monkeypatch.setattr(module.screen_utils, 'find_area', lambda **kwargs: FindAreaResultEnum.TRUE)
    context.check_battle_state(False, 100.0, check_battle_end_normal_result=True)
    context.stop_auto_battle()
    context.init_battle_context()
    checks.finish('_check_battle_end')
    assert context.last_check_end_result is None

    context.check_battle_state(False, 101.0, check_battle_end_normal_result=True)
    checks.finish('_check_battle_end')
    assert context.last_check_end_result == '普通战斗-完成'


def test_inflight_ocr_cannot_publish_result_after_stop(
    battle: tuple[AutoBattleContext, DelayedChecks], monkeypatch: pytest.MonkeyPatch,
) -> None:
    context, checks = battle

    def stop_during_recognition(**kwargs: Any) -> FindAreaResultEnum:
        context.stop_auto_battle()
        return FindAreaResultEnum.TRUE

    monkeypatch.setattr(module.screen_utils, 'find_area', stop_during_recognition)
    context.check_battle_state(False, 100.0, check_battle_end_defense_result=True)
    checks.finish('_check_battle_end')
    assert context.last_check_end_result is None


def test_distance_from_old_frame_cannot_change_new_fight_counters(
    battle: tuple[AutoBattleContext, DelayedChecks],
) -> None:
    context, checks = battle

    def distance(**kwargs: Any) -> list[MatchResult]:
        context.stop_auto_battle()
        context.init_battle_context()
        return [MatchResult(1, 0, 0, 12, 12, data='45m')]

    context.ctx.ocr_service.get_ocr_result_list.side_effect = distance
    context.check_battle_state(True, 100.0, check_distance=True)
    checks.finish('_check_distance_with_lock')
    assert context.last_check_distance == -1
    assert (context.with_distance_times, context.without_distance_times) == (0, 0)


def test_slow_flash_cannot_trigger_dodge_after_pause(
    battle: tuple[AutoBattleContext, DelayedChecks],
) -> None:
    context, checks = battle

    def classify(screen: object) -> SimpleNamespace:
        context.stop_auto_battle()
        return SimpleNamespace(class_idx=1)

    context.dodge_context._flash_model = SimpleNamespace(run=classify)
    context.check_battle_state(True, 100.0)
    checks.finish('check_dodge_flash')
    record = context.state_record_service.get_state_recorder(YoloStateEventEnum.DODGE_RED.value)
    assert record.last_record_time == -1


def test_switch_backup_result_after_stop_must_not_publish(
    battle: tuple[AutoBattleContext, DelayedChecks], monkeypatch: pytest.MonkeyPatch,
) -> None:
    context, checks = battle

    def ready(screen: object) -> bool:
        context.stop_auto_battle()
        return True

    monkeypatch.setattr(context, '_is_switch_backup_ready', ready)
    context.check_battle_state(True, 100.0)
    checks.finish('check_switch_backup')
    record = context.state_record_service.get_state_recorder('按键可用-切换后援')
    assert record.last_record_time == -1


def test_queued_agent_recognition_does_not_scan_after_stop(
    battle: tuple[AutoBattleContext, DelayedChecks], monkeypatch: pytest.MonkeyPatch,
) -> None:
    context, checks = battle
    scans: list[object] = []

    def detect(screen: object) -> list:
        scans.append(screen)
        return []

    monkeypatch.setattr(context.agent_context, '_check_agent_in_parallel', detect)
    context.check_battle_state(True, 100.0)
    context.stop_auto_battle()
    checks.finish('check_agent_related')
    assert not scans


def test_paused_battle_does_not_dispatch_new_checks(
    battle: tuple[AutoBattleContext, DelayedChecks],
) -> None:
    context, checks = battle
    context.stop_auto_battle()
    context.check_battle_state(True, 100.0)
    assert not checks.jobs
    assert context.state_record_service.get_state_recorder('按键可用-普通攻击').last_record_time == -1


def test_resume_checks_end_on_first_new_frame_without_waiting_old_interval(
    battle: tuple[AutoBattleContext, DelayedChecks], monkeypatch: pytest.MonkeyPatch,
) -> None:
    context, checks = battle
    context.auto_op = MagicMock()
    monkeypatch.setattr(context, 'start_context_async', lambda: None)
    context._check_end_interval = 5
    context._last_check_end_time = 100
    context.stop_auto_battle()
    context.resume_auto_battle()
    monkeypatch.setattr(module.screen_utils, 'find_area', lambda **kwargs: FindAreaResultEnum.TRUE)
    context.check_battle_state(False, 100.1, check_battle_end_normal_result=True)
    checks.finish('_check_battle_end')
    assert context.last_check_end_result == '普通战斗-完成'


def test_no_new_frames_during_scene_reset(
    battle: tuple[AutoBattleContext, DelayedChecks], monkeypatch: pytest.MonkeyPatch,
) -> None:
    context, checks = battle
    context.last_check_in_battle = True
    monkeypatch.setattr(context.agent_context, 'init_battle_agent_context', lambda: context.check_battle_state(True, 100.0))
    context.init_battle_context()
    assert not checks.jobs and not context.last_check_in_battle
    assert context.check_battle_state(True, 100.1)
    assert checks.jobs
