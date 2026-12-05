"""12 月 5 日全流程失败回归：只重放状态和画面，不操作真实游戏。"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from one_dragon.base.operation.operation_base import OperationResult
from one_dragon.base.operation.operation_round_result import OperationRoundResultEnum
from zzz_od.application.engagement_reward import engagement_reward_app as engagement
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
