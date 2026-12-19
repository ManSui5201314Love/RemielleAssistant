"""计划卡片改版保留原信号与条件参数，数字编辑允许清空后重填。"""
import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from one_dragon.base.config.config_item import ConfigItem
from zzz_od.application.charge_plan.charge_plan_config import (
    ChargePlanConfig,
    ChargePlanItem,
)
from zzz_od.game_data.compendium import CompendiumService
from zzz_od.gui.view.one_dragon.charge_plan_interface import (
    ChargePlanCard,
    ChargePlanInterface,
)


@pytest.fixture
def saved_plans(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr('one_dragon.utils.os_utils.get_path_under_work_dir', lambda *parts: str(tmp_path))
    page = ChargePlanInterface(Mock())
    page.config = ChargePlanConfig(1, 'one_dragon')
    page.config.add_plan(ChargePlanItem())
    page.update_plan_list_display = Mock()
    page.show_info_bar = Mock()
    yield page
    page.close()
    app.processEvents()


def test_undo_persists_and_never_overwrites_later_changes(saved_plans):
    page = saved_plans
    page._save_list_change([])
    assert not ChargePlanConfig(1, 'one_dragon').plan_list
    assert page._can_undo()
    page._on_cancel_clicked()
    assert len(ChargePlanConfig(1, 'one_dragon').plan_list) == 1
    assert not page._can_undo()
    page._save_list_change([])
    replacement = ChargePlanItem()
    page.config.add_plan(replacement)
    page._on_cancel_clicked()
    assert page.config.plan_list[0] is replacement
    page._save_list_change([])
    page.config = ChargePlanConfig(1, 'one_dragon')
    assert not page._can_undo()


def test_failed_undo_keeps_disk_and_memory_consistent(saved_plans, monkeypatch):
    page = saved_plans
    page._save_list_change([])
    with monkeypatch.context() as patch:
        patch.setattr('one_dragon.base.config.yaml_operator.YamlOperator.save', Mock(side_effect=OSError()))
        page._on_cancel_clicked()
    assert page.config.plan_list == page.config.data['plan_list'] == []
    assert not ChargePlanConfig(1, 'one_dragon').plan_list
    page.show_info_bar.assert_called_once()
    assert page._can_undo()
    page._on_cancel_clicked()
    assert len(ChargePlanConfig(1, 'one_dragon').plan_list) == 1


@pytest.fixture
def card(monkeypatch):
    app = QApplication.instance() or QApplication([])
    compendium = Mock()
    compendium.get_charge_plan_category_list.return_value = [ConfigItem(name) for name in ('实战模拟室', '恶名狩猎', '合成电池')]
    compendium.get_charge_plan_mission_type_list.return_value = []
    compendium.get_charge_plan_mission_list.return_value = []
    context = SimpleNamespace(compendium_service=compendium, team_config=SimpleNamespace(team_list=[]))
    monkeypatch.setattr('zzz_od.gui.view.one_dragon.charge_plan_interface.get_auto_battle_op_config_list', lambda **kwargs: [])
    widget = ChargePlanCard(context, 0, ChargePlanItem(), Mock())
    yield widget
    widget.close()
    app.processEvents()


def test_conditional_field_labels_follow_the_original_controls(card):
    for category in ('实战模拟室', '恶名狩猎', '合成电池'):
        card.plan.category_name = category
        card.init_with_plan(card.plan, card.config)
        for control, container in card._fields.items():
            assert control.isHidden() == container.isHidden()
        assert card.card_num_box.isHidden() == (category != '实战模拟室')
        assert card.notorious_hunt_buff_num_opt.isHidden() == (category != '恶名狩猎')
        assert card.predefined_team_opt.isHidden() == (category == '合成电池')


def test_transient_empty_number_does_not_raise_or_overwrite_plan(card):
    previous = card.plan.run_times
    card.run_times_input.blockSignals(True)
    card.run_times_input.clear()
    card.run_times_input.blockSignals(False)
    changed = QSignalSpy(card.changed)
    card._on_run_times_changed()
    assert card.plan.run_times == previous
    assert changed.count() == 0
    card.run_times_input.setText('7')
    assert card.plan.run_times == 7
    assert changed.count() == 1
    assert changed.at(0)[0] == 0


@pytest.fixture
def plan_page(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    service = CompendiumService()
    service.reload()
    monkeypatch.setattr('one_dragon.utils.os_utils.get_path_under_work_dir', lambda *parts: str(tmp_path))
    monkeypatch.setattr('zzz_od.gui.view.one_dragon.charge_plan_interface.get_auto_battle_op_config_list',
                        lambda **kwargs: [ConfigItem('全配队通用', '全配队通用')])
    ctx = SimpleNamespace(compendium_service=service, current_instance_idx=1, run_context=Mock(),
                          team_config=SimpleNamespace(team_list=[SimpleNamespace(name='测试队', idx=1)]))
    config = ChargePlanConfig(1, 'one_dragon')
    config.double_reward = True
    ctx.run_context.get_config.return_value = config
    widget = ChargePlanInterface(ctx)
    widget.resize(556, 920)
    widget.on_interface_shown()
    widget.show()
    app.processEvents()
    yield widget
    widget.close()
    app.processEvents()
    widget.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_reward_settings_fit_narrow_page_and_persist_independently(plan_page):
    page = plan_page
    group = page.double_reward_group
    spy = QSignalSpy(group.expandAni.finished)
    QTest.mouseClick(group.card.expandButton, Qt.MouseButton.LeftButton)
    assert spy.count() or spy.wait(2200)
    QApplication.processEvents()
    patrol = page.area_patrol_double_reward_config_card
    combat = page.combat_simulation_double_reward_config_card
    toggle = page.patrol_reward_opt.btn
    assert page.config.double_reward and not page.config.patrol_reward_enabled
    assert not patrol.isEnabled() and combat.isEnabled()
    for control in (toggle, combat.auto_battle_combo_box, patrol.mission_type_combo_box):
        assert control.isVisible()
        assert control.visibleRegion().boundingRect().width() == control.width()
    QTest.mouseClick(toggle.indicator, Qt.MouseButton.LeftButton)
    assert patrol.isEnabled()
    choice = patrol.mission_type_combo_box
    choice.setCurrentIndex((choice.currentIndex() + 1) % choice.count())
    patrol.predefined_team_opt.setCurrentIndex(1)
    assert not patrol.auto_battle_combo_box.isVisible()
    QTest.mouseClick(page.double_reward_opt.btn.indicator, Qt.MouseButton.LeftButton)
    loaded = ChargePlanConfig(1, 'one_dragon')
    assert not loaded.double_reward and loaded.patrol_reward_enabled
    plan = loaded.area_patrol_double_reward_config
    assert plan.mission_type_name == choice.currentData() and plan.mission_name is None
    assert plan.predefined_team_idx == 1
    assert ChargePlanConfig.validate_item(page.ctx, plan) is None
    page.ctx.run_context.get_config.return_value = loaded
    # 模拟切号后刚读完设置就关闭窗口，回写不能落到已销毁的 Qt 对象上。
    page.on_interface_shown()
    assert patrol.isEnabled() and not combat.isEnabled()
    assert patrol.predefined_team_opt.currentData() == 1


def test_changing_category_does_not_keep_an_unrelated_hidden_mission(plan_page):
    page = plan_page
    page.config.add_plan(ChargePlanItem())
    page.update_plan_list_display()
    card = page.card_list[0]
    assert card.plan.mission_name
    card.category_combo_box.setCurrentIndex(card.category_combo_box.findData('区域巡防'))
    assert not card.plan.mission_type_name and card.plan.mission_name is None
    card.mission_type_combo_box.setCurrentIndex(0)
    loaded = ChargePlanConfig(1, 'one_dragon').plan_list[0]
    assert loaded.mission_name is None and loaded.mission_type_name == card.mission_type_combo_box.currentData()
    assert ChargePlanConfig.validate_item(page.ctx, loaded) is None
    event = page.combat_simulation_double_reward_config_card
    event.mission_type_combo_box.setCurrentIndex(1)
    assert event.plan.mission_name is None and event.mission_combo_box.currentIndex() == -1
    event.mission_combo_box.setCurrentIndex(0)
    reloaded = ChargePlanConfig(1, 'one_dragon').combat_simulation_double_reward_config
    assert reloaded.mission_name == event.mission_combo_box.currentData()
    assert ChargePlanConfig.validate_item(page.ctx, reloaded) is None
