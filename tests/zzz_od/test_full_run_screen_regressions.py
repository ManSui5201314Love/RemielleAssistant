"""12 月 5 日全流程失败回归：只重放状态和画面，不操作真实游戏。"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.operation.operation_round_result import OperationRoundResultEnum
from zzz_od.application.coffee import coffee_app as coffee
from zzz_od.application.commission_assistant import (
    commission_assistant_app as commission,
)
from zzz_od.application.engagement_reward import engagement_reward_app as engagement
from zzz_od.application.life_on_line import life_on_line_app as life
from zzz_od.application.scratch_card import scratch_card_app as scratch
from zzz_od.application.suibian_temple.operations.suibian_temple_auto_manage import (
    SuibianTempleAutoManage,
)
from zzz_od.hollow_zero import hollow_battle, hollow_runner
from zzz_od.hollow_zero.event import critical_stage
from zzz_od.hollow_zero.game_data.hollow_zero_event import HollowZeroSpecialEvent
from zzz_od.operation import transport


def operation(cls):
    """保留真实节点方法与返回协议，只替换输入和计时。"""
    op = cls.__new__(cls)
    op.ctx = Mock()
    op.last_screenshot = object()
    op._after_round_wait = Mock()
    return op


@pytest.mark.parametrize('world, fallback, expected', [
    (None, None, None),
    ('大世界-普通', None, '大世界-普通'),
    ('大世界-勘域', None, '大世界-勘域'),
    (None, '信息', '信息'),
    (None, '星期', '星期'),
    (None, '点单', '点单'),
])
def test_coffee_loading_reuses_parent_frame_without_failed_child(monkeypatch, world, fallback, expected):
    op = operation(coffee.CoffeeApp)
    op.check_and_update_current_screen = Mock(return_value=world)
    op.round_by_find_area_binary = Mock(return_value=(op.round_success('信息') if fallback == '信息'
                                                     else op.round_retry('未找到 信息')))
    def find(screen, screen_name, area_name):
        return op.round_success(area_name) if area_name == fallback else op.round_retry(f'未找到 {area_name}')
    op.round_by_find_area = Mock(side_effect=find)
    child = Mock(execute=Mock(return_value=OperationResult(False, '未到达大世界')))
    monkeypatch.setattr(coffee, 'WaitNormalWorld', Mock(return_value=child), raising=False)
    result = op.wait_world()
    assert result.is_success == (expected is not None)
    if expected is not None:
        assert result.status == expected
    else:
        assert result.result == OperationRoundResultEnum.RETRY
        assert result.status == '未到达大世界'
    child.execute.assert_not_called()
    op.ctx.controller.screenshot.assert_not_called()
    if fallback != '点单':
        op.check_and_update_current_screen.assert_called_once_with(
            op.last_screenshot, screen_name_list=['大世界-普通', '大世界-勘域'])


@pytest.mark.parametrize('module, cls, method', [
    (scratch, scratch.ScratchCardApp, 'wait_world'),
    (life, life.LifeOnLineApp, 'click_finished'),
    (commission, commission.CommissionAssistantApp, 'on_finishing'),
])
@pytest.mark.parametrize('ready', [False, True])
def test_other_world_probes_do_not_create_failed_child_operations(monkeypatch, module, cls, method, ready):
    op = operation(cls)
    op.check_and_update_current_screen = Mock(return_value='大世界-普通' if ready else None)
    for name in ('round_by_find_area', 'round_by_find_area_binary', 'round_by_find_and_click_area'):
        setattr(op, name, Mock(return_value=op.round_retry('未命中')))
    op.round_by_click_area = Mock()
    op.ctx.ocr.crop_and_run_ocr.return_value = {}
    op.run_record = Mock()
    op.fishing_done = False
    op.fishing_btn_pressed = None
    child = Mock(execute=Mock(return_value=OperationResult(False, '未到达大世界')))
    monkeypatch.setattr(module, 'WaitNormalWorld', Mock(return_value=child), raising=False)
    result = getattr(op, method)()
    assert result.is_success is ready
    child.execute.assert_not_called()
    op.ctx.controller.screenshot.assert_not_called()
    if module is life:
        assert op.run_record.add_times.called is ready


@pytest.mark.parametrize('code, success', [('missing_plan', True), ('missing_battle', True), ('config_error', False)])
def test_optional_charge_after_coffee_checks_configuration_before_constructing_child(code, success):
    op = operation(coffee.CoffeeApp)
    op.config = SimpleNamespace(run_charge_plan_afterwards=True)
    op.ctx.current_instance_idx = 1
    op.ctx.run_context.get_application_issues.return_value = [ApplicationIssue(code, '体力计划尚未就绪', 'charge_plan')]
    op.ctx.run_context.get_application.return_value = Mock(execute=Mock(return_value=OperationResult(True, '已进入未配置的子流程')))
    result = op.charge_plan_afterwards()
    assert result.is_success is success and '体力计划尚未就绪' in result.status
    op.ctx.run_context.get_application.assert_not_called()
    if success:
        assert result.data['skipped_apps'][0]['app_id'] == 'charge_plan'


def test_shop_signin_recovers_game_screen_after_a_previous_task_failure(monkeypatch):
    from zzz_od.context.zzz_context import ZContext
    from zzz_od.operation import back_to_normal_world
    ctx = ZContext.__new__(ZContext)
    ctx.__dict__['run_context'] = SimpleNamespace(is_context_stop=False)
    recovery = Mock(return_value=Mock(execute=Mock(return_value=OperationResult(True, '已返回大世界'))))
    monkeypatch.setattr(back_to_normal_world, 'BackToNormalWorld', recovery)
    assert ctx.recover_for_next_application('daily_signin').success
    recovery.assert_called_once_with(ctx, ensure_normal_world=True, timeout_seconds=60)


@pytest.mark.parametrize('previous_success', [False, True])
def test_reward_cleanup_preserves_actual_result(monkeypatch, previous_success):
    op = operation(engagement.EngagementRewardApp)
    op._previous_node = None
    op._previous_round_result = op.round_success('已领取', {'claimed': True}) if previous_success else op.round_fail('活跃度未满')
    monkeypatch.setattr(engagement, 'BackToNormalWorld', Mock(return_value=Mock(execute=Mock(
        return_value=OperationResult(True, '已返回')))))
    result = op.back_afterwards()
    assert result.is_success is previous_success
    assert result.status == op.previous_node.status
    assert result.data == op.previous_node.data


def test_reward_cleanup_failure_is_not_reported_as_success(monkeypatch):
    op = operation(engagement.EngagementRewardApp)
    op._previous_node, op._previous_round_result = None, op.round_success('活跃度已满')
    monkeypatch.setattr(engagement, 'BackToNormalWorld', Mock(return_value=Mock(execute=Mock(
        return_value=OperationResult(False, '未能返回大世界')))))
    result = op.back_afterwards()
    assert result.is_fail and result.status == '未能返回大世界'


def test_battle_result_takes_fresh_frame_and_hands_off_resonium(monkeypatch):
    op = operation(hollow_battle.HollowBattle)
    fresh = object()
    op.screenshot = Mock(return_value=fresh)
    monkeypatch.setattr(hollow_battle.time, 'sleep', Mock())
    op.round_by_find_and_click_area = Mock(return_value=op.round_retry('无周期上限'))
    op.round_by_ocr_and_click = Mock(return_value=op.round_retry('无确定'))
    op.round_by_click_area = Mock()
    choose = Mock(return_value=HollowZeroSpecialEvent.RESONIUM_CHOOSE.value.event_name)
    monkeypatch.setattr(critical_stage.hollow_event_utils, 'check_bottom_choose', choose)
    monkeypatch.setattr(critical_stage.hollow_event_utils, 'check_in_hollow', Mock(return_value=None))
    result = op.after_battle()
    op.screenshot.assert_called_once()
    assert choose.call_args.args[1] is fresh
    assert result.is_success
    op.round_by_ocr_and_click.assert_not_called()
    op.round_by_click_area.assert_not_called()


def test_unknown_battle_result_does_not_blindly_click(monkeypatch):
    op = operation(hollow_battle.HollowBattle)
    op.screenshot = Mock(return_value=object())
    monkeypatch.setattr(hollow_battle.time, 'sleep', Mock())
    monkeypatch.setattr(critical_stage.hollow_event_utils, 'check_bottom_choose', Mock(return_value=None))
    monkeypatch.setattr(critical_stage.hollow_event_utils, 'check_in_hollow', Mock(return_value=None))
    op.round_by_find_and_click_area = Mock(return_value=op.round_retry('无周期上限'))
    op.round_by_ocr_and_click = Mock(return_value=op.round_retry('无确定'))
    op.round_by_click_area = Mock()
    assert op.after_battle().result == OperationRoundResultEnum.RETRY
    op.round_by_click_area.assert_not_called()


def test_critical_stage_loading_then_battle_keeps_critical_handler(monkeypatch):
    op = operation(critical_stage.CriticalStage)
    op._handlers = []
    monkeypatch.setattr(critical_stage.hollow_event_utils, 'check_battle_screen',
                        Mock(side_effect=[None, HollowZeroSpecialEvent.IN_BATTLE.value.event_name]))
    monkeypatch.setattr(critical_stage.hollow_event_utils, 'check_event_text_and_run',
                        Mock(return_value=op.round_retry('未识别到事件')))
    first = op.check_screen()
    assert first.result == OperationRoundResultEnum.WAIT
    second = op.check_screen()
    assert second.is_success and second.status == HollowZeroSpecialEvent.IN_BATTLE.value.event_name
    child = Mock(return_value=Mock(execute=Mock(return_value=OperationResult(True, '普通战斗-完成'))))
    monkeypatch.setattr(critical_stage, 'HollowBattle', child)
    assert op.load_auto_op().is_success
    assert child.call_args.kwargs['is_critical_stage'] is True


@pytest.mark.parametrize('words, locked', [({'经营日志': [], 'LOCKED': []}, True),
                                         ({'经营日志': [], '开始托管': []}, False),
                                         ({'LOCKED': [], '其他页面': []}, False)])
def test_temple_locked_hosting_cannot_click_through_modal(words, locked):
    op = operation(SuibianTempleAutoManage)
    op.ctx.ocr.run_ocr.return_value = words
    op.round_by_ocr_and_click_by_priority = Mock(return_value=op.round_success('开始托管'))
    result = op.check_and_stop_hosting()
    if locked:
        assert result.is_fail and '未解锁' in result.status
        op.round_by_ocr_and_click_by_priority.assert_not_called()
    else:
        assert result.is_success


def test_missing_map_next_node_returns_retry_instead_of_attribute_error():
    op = operation(hollow_runner.HollowRunner)
    target = SimpleNamespace(entry=SimpleNamespace(entry_name='战斗'), next_node_to_move=None)
    op.ctx.withered_domain.get_next_to_move.return_value = target
    op._save_debug_image = Mock()
    result = op.try_move_by_map(op.last_screenshot, 100, Mock())
    assert result.result == OperationRoundResultEnum.RETRY
    assert result.status == '自动寻路失败'
    op.ctx.controller.click.assert_not_called()


def test_nested_hollow_failure_keeps_the_original_reason(monkeypatch):
    op = operation(hollow_runner.HollowRunner)
    op.ctx.withered_domain.data_service.get_normal_event_by_name.return_value = SimpleNamespace(is_entry_opt=False)
    op._special_event_handlers = {}
    child = Mock(execute=Mock(return_value=OperationResult(False, '未识别到可选插件')))
    monkeypatch.setattr(hollow_runner, 'NormalEventHandler', Mock(return_value=child))
    result = op._handle_event(op.last_screenshot, '邦布插件')
    assert '邦布插件' in result.status and '未识别到可选插件' in result.status


def test_open_map_recovers_recognized_compendium_and_rechecks_fresh_frame(monkeypatch):
    op = operation(transport.Transport)
    op.is_map_screen = Mock(side_effect=[False, True])
    op.round_by_find_and_click_area = Mock(return_value=op.round_retry('未找到 地图'))
    recovery = Mock(check_compendium=Mock(return_value=op.round_success('关闭快捷手册')))
    monkeypatch.setattr(transport, 'BackToNormalWorld', Mock(return_value=recovery))
    result = op.open_map()
    assert result.result == OperationRoundResultEnum.WAIT
    assert '快捷手册' in result.status
    assert op.open_map().is_success
    op.round_by_find_and_click_area.assert_called_once()
