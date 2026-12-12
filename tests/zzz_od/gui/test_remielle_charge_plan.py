"""计划卡片改版保留原信号与条件参数，数字编辑允许清空后重填。"""
import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication

from one_dragon.base.config.config_item import ConfigItem
from zzz_od.application.charge_plan.charge_plan_config import (
    ChargePlanConfig,
    ChargePlanItem,
)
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
