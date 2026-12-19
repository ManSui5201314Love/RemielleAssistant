"""来自上游十二月增量的运行契约。只调用离线识别或模拟输入设备。"""
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from one_dragon.base.config.yaml_operator import YamlOperator
from one_dragon.base.controller.pc_button.keyboard_mouse_controller import (
    KeyboardMouseController,
)
from one_dragon.base.screen.template_loader import TemplateLoader
from zzz_od.application.charge_plan.charge_plan_app import ChargePlanApp
from zzz_od.application.charge_plan.charge_plan_config import (
    ChargePlanConfig,
    ChargePlanItem,
)
from zzz_od.auto_battle.agent_state.agent_state_checker import (
    check_length_by_foreground_color,
)
from zzz_od.game_data.agent import AgentEnum
from zzz_od.game_data.compendium import CompendiumService
from zzz_od.game_data.target_state import DETECTION_TASKS


def test_robin_star_distinguishes_idle_glow_and_filled_segments():
    loader = TemplateLoader()
    ctx = SimpleNamespace(template_loader=loader)
    star = next(s for s in AgentEnum.ROBIN.value.state_list if s.template_id == 'robin_star')
    rect = loader.get_template('agent_state', 'robin_star_3_3').get_template_rect_by_point()
    assert (rect.x1, rect.x2) == (768, 796)
    screen = np.zeros((1080, 1920, 3), np.uint8)
    strip = screen[100:101, 768:796]
    for hsv, expected in [((100, 35, 42), 0), ((100, 20, 134), 160), ((118, 158, 255), 160), ((10, 220, 250), 0)]:
        strip[:] = cv2.cvtColor(np.uint8([[hsv]]), cv2.COLOR_HSV2RGB)
        assert check_length_by_foreground_color(ctx, screen, star, 3, 3) == expected
    strip[:, :14] = [0, 186, 255]
    assert check_length_by_foreground_color(ctx, screen, star, 3, 3) == 80


def test_new_boss_has_matching_template_and_registered_state():
    task = next(item for item in DETECTION_TASKS for s in item.state_definitions if s.state_name == '首领-新生之结')
    template = TemplateLoader().get_template('target_state', 'boss_xinsheng')
    assert template.raw.shape[:2] == template.mask.shape[:2]
    assert any(s.check_params.get('template_name') == 'target_state/boss_xinsheng' for s in task.state_definitions)


def test_new_missions_are_valid_for_charge_plan():
    book = CompendiumService()
    book.reload()
    ctx = SimpleNamespace(compendium_service=book)
    for category, name in [('区域巡防', '扈从与私兵'), ('专业挑战室', '复写体·僭越者'), ('恶名狩猎', '新生之结·无名容盏')]:
        item = ChargePlanItem(category_name=category, mission_type_name=name, mission_name=None)
        assert ChargePlanConfig.validate_item(ctx, item) is None


def test_release_does_not_trust_missing_keyboard_state_or_synthesize_mouse_click(monkeypatch):
    from one_dragon.base.controller.pc_button import keyboard_mouse_controller as module

    keyboard, mouse = Mock(), Mock()
    monkeypatch.setattr(module.keyboard, 'Controller', lambda: keyboard)
    monkeypatch.setattr(module.mouse, 'Controller', lambda: mouse)
    controller = KeyboardMouseController()
    controller.release('w')
    keyboard.release.assert_called_once()
    controller.release('mouse_right')
    mouse.release.assert_not_called()
    controller.press('not-a-real-key')
    keyboard.press.assert_not_called()
    controller.press('a')
    controller.press('s')
    keyboard.release.side_effect = [OSError('mock'), None]
    controller.reset()
    assert keyboard.release.call_count == 3
    assert len(controller._pressed_keys) == 1
    keyboard.release.side_effect = None
    controller.reset()
    assert not controller._pressed_keys


@pytest.mark.parametrize('raw,expected', [
    ('剩余 2/5', 2), ('1／2', 1), ('0/5', 0), ('25', 2), ('1', None),
    ('6/5', None), ('0/0', None), ('1/20', None), ('-1/2', None), ('1.2/3', None), ('', None), (None, None),
])
def test_reward_count_fails_closed(raw, expected):
    assert ChargePlanApp._get_reward_times(raw) == expected


def test_existing_event_switch_never_opts_into_patrol_or_bills_saved_plan():
    cfg = ChargePlanConfig.__new__(ChargePlanConfig)
    YamlOperator.__init__(cfg, file_path=None)
    cfg.plan_list = []
    cfg.data = {'double_reward': True}
    assert not cfg.patrol_reward_enabled
    cfg.patrol_reward_enabled = True
    assert cfg.patrol_reward_enabled
    saved = ChargePlanItem()
    cfg.plan_list = [saved]
    extra = ChargePlanItem()
    cfg.add_plan_run_times(extra)
    assert saved.run_times == 0 and extra.run_times == 1


@pytest.mark.parametrize('patrol,power,count,expected', [
    (True, 120, '4/5', 2), (True, 59, '1/5', 0), (True, 240, '0/5', 0),
    (False, 80, '5/5', 4), (False, 160, '3/5', 3),
])
def test_event_uses_only_authorized_category_and_does_not_change_regular_plan(monkeypatch, patrol, power, count, expected):
    from zzz_od.application.charge_plan import charge_plan_app

    book = CompendiumService()
    book.reload()
    cfg = ChargePlanConfig.__new__(ChargePlanConfig)
    YamlOperator.__init__(cfg, file_path=None)
    cfg.data = {'double_reward': not patrol, 'patrol_reward_enabled': patrol}
    original = cfg.area_patrol_double_reward_config if patrol else cfg.combat_simulation_double_reward_config
    original.run_times = 1
    original.plan_times = 8
    cfg.plan_list = [original]
    if patrol:
        cfg.area_patrol_double_reward_config = original
    else:
        cfg.combat_simulation_double_reward_config = original
    ctx = SimpleNamespace(compendium_service=book, screen_loader=Mock(), ocr=Mock())
    ctx.ocr.run_ocr_single_line.side_effect = ['三倍', count]
    transport = Mock()
    monkeypatch.setattr(charge_plan_app, 'TransportByCompendium', transport)
    monkeypatch.setattr(charge_plan_app.cv2_utils, 'crop_image_only', Mock())
    app = SimpleNamespace(ctx=ctx, config=cfg, battery_charge=power, temp_plan=None,
                          round_success=Mock(), round_by_op_result=Mock(), screenshot=Mock(),
                          _get_reward_times=ChargePlanApp._get_reward_times, _is_reward_event=ChargePlanApp._is_reward_event)
    ChargePlanApp.check_double_reward_event(app)
    if power >= (60 if patrol else 20):
        transport.assert_called_once_with(ctx, '训练', original.category_name)
    else:
        transport.assert_not_called()
    if expected:
        assert app.temp_plan.plan_id != original.plan_id
        assert app.temp_plan.run_times == 0
        assert (app.temp_plan.plan_times if patrol else int(app.temp_plan.card_num)) == expected
        cfg.add_plan_run_times(app.temp_plan)
        assert original.run_times == 1 and app.temp_plan.run_times == 1
    else:
        assert app.temp_plan is None
