"""任务配置检查只读配置，不创建应用、不发送游戏输入。"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from zzz_od.application.task_preparation import TaskPreparation


@pytest.fixture
def preparation(tmp_path):
    configs = {}
    ctx = SimpleNamespace(
        game_account_config=SimpleNamespace(game_path='game.exe'),
        run_context=SimpleNamespace(get_config=lambda key, idx, group: configs[key]),
        team_config=SimpleNamespace(get_team_by_idx=lambda idx: None),
        model_config=SimpleNamespace(flash_classifier='flash', lost_void_det='lost', hollow_zero_event='hollow'),
    )
    service = TaskPreparation(ctx, config_root=tmp_path, model_exists=lambda *args: True)
    return service, configs, ctx


def test_empty_consumption_plans_have_actionable_issue(preparation):
    service, configs, _ = preparation
    for app_id in ('charge_plan', 'notorious_hunt'):
        configs[app_id] = SimpleNamespace(plan_list=[])
        issues = service.check(app_id, 1, 'one_dragon')
        assert any(issue.code == 'missing_plan' and issue.app_id == app_id for issue in issues)
        assert all(issue.main_route == 'tasks_interface' for issue in issues)


def test_current_team_and_all_routes_remain_valid_defaults(preparation):
    service, configs, _ = preparation
    (service.config_root / 'auto_battle').mkdir()
    (service.config_root / 'auto_battle' / '通用.sample.yml').write_text('handlers: []', encoding='utf-8')
    configs['charge_plan'] = SimpleNamespace(plan_list=[SimpleNamespace(predefined_team_idx=-1, auto_battle_config='通用', plan_times=1)])
    configs['world_patrol'] = SimpleNamespace(route_list='', auto_battle='通用')
    assert service.check('charge_plan', 1, 'one_dragon') == []
    assert service.check('world_patrol', 1, 'one_dragon') == []


def test_simple_reward_does_not_require_combat_model_or_create_config(preparation):
    service, _, ctx = preparation
    service.model_exists = Mock(return_value=False)
    ctx.run_context.get_config = Mock(side_effect=AssertionError('不应创建配置'))
    assert service.check('email', 1, 'one_dragon') == []
    service.model_exists.assert_not_called()


def test_missing_battle_script_and_deleted_team_are_both_reported(preparation):
    service, configs, _ = preparation
    configs['charge_plan'] = SimpleNamespace(plan_list=[SimpleNamespace(predefined_team_idx=99, auto_battle_config='已删除', plan_times=1)])
    assert {item.code for item in service.check('charge_plan', 2, 'one_dragon')} == {'missing_team', 'missing_battle'}


def test_config_failure_is_visible_and_not_treated_as_ready(preparation):
    service, _, ctx = preparation
    ctx.run_context.get_config = Mock(side_effect=ValueError('配置损坏'))
    issues = service.check('charge_plan', 1, 'one_dragon')
    assert issues[0].code == 'config_error'
    assert '配置损坏' in issues[0].message


def test_missing_profile_is_not_silently_replaced(preparation):
    service, configs, _ = preparation
    configs['lost_void'] = SimpleNamespace(challenge_config='已删除')
    assert any(issue.code == 'missing_profile' for issue in service.check('lost_void', 1, 'one_dragon'))


def test_no_account_and_group_configuration_cross_talk(preparation):
    service, _, ctx = preparation
    ctx.run_context.get_config = Mock(return_value=SimpleNamespace(plan_list=[]))
    service.check('charge_plan', 3, 'weekly')
    ctx.run_context.get_config.assert_called_once_with('charge_plan', 3, 'weekly')


def test_invalid_plan_does_not_disappear_among_valid_plans(preparation):
    service, configs, _ = preparation
    configs['charge_plan'] = SimpleNamespace(plan_list=[SimpleNamespace(predefined_team_idx=-1, auto_battle_config='', plan_times=-5)])
    assert any(issue.code == 'invalid_plan' for issue in service.check('charge_plan', 1, 'one_dragon'))


def test_shiyu_automatic_in_game_team_scan_does_not_require_legacy_team_flags(preparation):
    service, configs, _ = preparation
    configs['shiyu_defense'] = SimpleNamespace(team_list=[])
    assert service.check('shiyu_defense', 1, 'one_dragon') == []


def test_zero_target_count_remains_valid_disabled_plan(preparation):
    service, configs, _ = preparation
    configs['charge_plan'] = SimpleNamespace(plan_list=[SimpleNamespace(plan_times=0)])
    assert service.check('charge_plan', 1, 'one_dragon') == []


def test_automatic_battle_uses_shared_config_instead_of_nonexistent_factory_config(preparation):
    service, _, ctx = preparation
    (service.config_root / 'auto_battle').mkdir()
    (service.config_root / 'auto_battle' / '通用.sample.yml').write_text('handlers: []', encoding='utf-8')
    ctx.battle_assistant_config = SimpleNamespace(auto_battle_config='通用')
    assert service.check('auto_battle', 1, 'one_dragon') == []


def test_broken_game_settings_are_reported_for_reward_tasks(preparation):
    service, _, ctx = preparation
    class BrokenAccount:
        @property
        def game_path(self):
            raise ValueError('账户配置损坏')
    ctx.game_account_config = BrokenAccount()
    issues = service.check('email', 1, 'one_dragon')
    assert issues and issues[0].code == 'config_error'
    assert '账户配置损坏' in issues[0].message


def test_daily_signin_is_an_in_game_shop_task_and_requires_game_path(preparation):
    service, configs, ctx = preparation
    ctx.game_account_config.game_path = ''
    configs['daily_signin'] = SimpleNamespace(selected_sign='hou_hou_bakery')
    ctx.run_context.is_app_registered = Mock(return_value=True)
    issue = next(item for item in service.check('daily_signin', 1, 'one_dragon') if item.code == 'game_path')
    assert (issue.main_route, issue.sub_route) == ('app_accounts_interface', 'setting_instance_interface')


@pytest.mark.parametrize('selected', ['', 'deleted_shop'])
def test_missing_daily_signin_selection_is_a_skippable_configuration_issue(preparation, selected):
    service, configs, ctx = preparation
    configs['daily_signin'] = SimpleNamespace(selected_sign=selected)
    ctx.run_context.is_app_registered = Mock(return_value=False)
    issues = service.check('daily_signin', 1, 'one_dragon')
    assert any(issue.code == 'missing_selection' and issue.can_skip_task for issue in issues)


def test_wrong_current_account_is_not_checked_using_another_accounts_settings(preparation):
    service, _, ctx = preparation
    ctx.current_instance_idx = 2
    ctx.run_context.get_config = Mock(side_effect=AssertionError('不能读取另一个账号的设置'))
    assert service.check('charge_plan', 1, 'one_dragon')[0].code == 'account_mismatch'
    ctx.run_context.get_config.assert_not_called()


def test_boolean_team_index_is_rejected(preparation):
    service, configs, _ = preparation
    configs['charge_plan'] = SimpleNamespace(plan_list=[SimpleNamespace(predefined_team_idx=True, auto_battle_config='none', plan_times=1)])
    assert any(issue.code == 'missing_team' for issue in service.check('charge_plan', 1, 'one_dragon'))
