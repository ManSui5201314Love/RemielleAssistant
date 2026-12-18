"""离线走完记忆、清单修改、用户确认、调度与原会话回执。"""
from __future__ import annotations

import json
import time
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult,
    RunFinishReason,
    TaskOutcome,
)
from one_dragon.base.operation.operation_base import OperationResult
from zzz_od.ai.provider import Reply, ToolCall
from zzz_od.game_data.compendium import CompendiumService
from zzz_od.gui.services.chat_controller import ChatController


def until(predicate):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return
        QTest.qWait(5)
    raise AssertionError('对话没有收到预期信号')


@pytest.fixture
def host(tmp_path: Path):
    app = QApplication.instance() or QApplication([])
    names = {'coffee': '咖啡店', 'random_play': '录像店营业', 'charge_plan': '体力刷本',
             'scratch_card': '刮刮卡', 'engagement_reward': '活跃度奖励', 'notorious_hunt': '恶名狩猎'}
    group = SimpleNamespace(app_list=[SimpleNamespace(app_id=key, enabled=True) for key in names])
    run = SimpleNamespace(
        is_busy=False, stop_generation=0, is_app_registered=lambda key: key in names or key == 'one_dragon',
        is_app_standalone_available=lambda key: key in names, get_application_name=names.__getitem__,
        get_application_issues=Mock(return_value=[]), get_run_record=Mock(return_value=None),
        submit_application=Mock(), submission_progress=Mock(return_value=None),
        get_config=Mock(return_value=SimpleNamespace(plan_list=[])),
    )
    book = CompendiumService()
    book.reload()
    ctx = SimpleNamespace(current_instance_idx=1, ready_for_application=True, run_context=run, compendium_service=book,
                          app_group_manager=SimpleNamespace(get_one_dragon_group_config=lambda account: group),
                          one_dragon_config=SimpleNamespace(instance_list=[SimpleNamespace(idx=1, name='绳匠甲')]))
    future = Future()
    schedules = SimpleNamespace(submit_plan=Mock(return_value=future))
    model = Mock()
    controller = ChatController(ctx, schedules, root=tmp_path, provider_factory=lambda *_: model)
    assert controller.save_settings('v4', 'high', 'offline-example', web_search=False, auto_approve=True)
    yield SimpleNamespace(c=controller, run=run, ctx=ctx, submit=schedules.submit_plan,
                          model=model, future=future, app=app, names=names)
    controller.shutdown()
    app.processEvents()


def draft(h, text='帮我做日常', args=None, name='draft_task_plan'):
    h.model.complete.side_effect = [
        Reply('', [ToolCall('plan', name, json.dumps(args or {}))]), Reply('收到。')]
    assert h.c.send(text)
    until(lambda: h.c.pending_approval or not h.c.busy)
    assert h.c.pending_approval, h.c.status_text
    return h.c.pending_approval


def edit(h, action, value):
    before = h.c.pending_approval
    assert h.c.edit_task_plan(before['id'], before['plan']['revision'], action, value)
    return h.c.pending_approval['plan']


def selected(plan):
    return [row['id'] for row in plan['rows'] if row['checked']]


@pytest.mark.parametrize('name', ['draft_task_plan', 'start_task'])
def test_minimal_daily_manual_review_and_final_receipt(host, name):
    h = host
    pending = draft(h, args={'app_id': 'one_dragon'} if name == 'start_task' else {}, name=name)
    assert selected(pending['plan']) == ['scratch_card', 'coffee', 'random_play', 'engagement_reward']
    h.submit.assert_not_called()
    edit(h, 'toggle', 'coffee')
    edit(h, 'up', 'engagement_reward')
    edit(h, 'add', 'notorious_hunt')
    assert not h.c.edit_task_plan(pending['id'], 0, 'toggle', 'scratch_card')
    assert h.model.complete.call_count == 1
    h.c.approve(pending['id'], True)
    h.c.approve(pending['id'], True)
    until(lambda: not h.c.busy)
    h.submit.assert_called_once()
    selection, generation = h.submit.call_args.args
    assert selection.app_ids == ('scratch_card', 'engagement_reward', 'random_play', 'notorious_hunt')
    assert selection.account == 1 and generation == 0 and not selection.configs
    h.run.submit_application.assert_not_called()
    receipt = next(m['task_receipt'] for m in h.c.messages if 'task_receipt' in m)
    assert not receipt['automatic'] and receipt['state'] == 'accepted'
    h.future.set_result(ApplicationRunResult(
        RunFinishReason.COMPLETED, 'one_dragon', 1, 'one_dragon', report_id='batch',
        operation_result=OperationResult(True),
        task_results=tuple(TaskOutcome(key, 1, 'one_dragon', 'succeeded', '完成') for key in selection.app_ids)))
    h.c.task_tracker.poll()
    h.c.reload()
    receipt = next(m['task_receipt'] for m in h.c.messages if 'task_receipt' in m)
    assert receipt['state'] == 'completed'
    assert [r['name'] for r in receipt['tasks']] == [h.names[key] for key in selection.app_ids]


def test_remember_my_daily_across_conversations_then_override_and_forget(host):
    h = host
    h.model.complete.side_effect = [Reply('我记下了。')]
    assert h.c.send('以后我的日常就是先开录像店，再买咖啡，不做刮刮卡')
    until(lambda: not h.c.busy)
    entries = h.c.memory_snapshot()['entries']
    assert len(entries) == 1 and entries[0]['topic'] == '日常安排'
    h.c.new_conversation()
    pending = draft(h)
    assert selected(pending['plan']) == ['random_play', 'coffee']
    assert '记忆' in pending['plan']['source']
    h.c.approve(pending['id'], False)
    until(lambda: not h.c.busy)
    pending = draft(h, '今天只刮刮卡', {'app_ids': ['scratch_card']})
    assert selected(pending['plan']) == ['scratch_card']
    h.c.approve(pending['id'], False)
    until(lambda: not h.c.busy)
    assert h.c.memory_snapshot()['entries'] == entries
    current = h.c.memory_snapshot()
    assert h.c.delete_memory(1, current['revision'], entries[0]['id'])
    assert len(selected(draft(h)['plan'])) == 4
    h.c.cancel()
    until(lambda: not h.c.busy)
    h.submit.assert_not_called()


def test_charge_target_comes_from_real_compendium_and_counts_are_isolated(host):
    h = host
    options = h.c.task_planner.options(1, {'query': '丁尼'})
    mission = next(r for r in options['missions'] if '丁尼' in r['label'])
    pending = draft(h, '帮我刷两次丁尼，其他不做', {
        'app_ids': ['charge_plan'], 'mission_id': mission['id'], 'times': 2})
    assert pending['plan']['times'] == 2
    assert edit(h, 'times', 3)['times'] == 3
    h.c.approve(pending['id'], True)
    until(lambda: not h.c.busy)
    temp = dict(h.submit.call_args.args[0].configs)['charge_plan']
    assert not temp.loop and not temp.is_restore_charge_enabled and not temp.double_reward
    item = temp.plan_list[0]
    assert item.plan_times == 3 and item.mission_name == '赏金专项'
    temp.add_plan_run_times(item)
    assert item.run_times == 1 and temp.file_path is None and not h.run.get_config.return_value.plan_list


@pytest.mark.parametrize('change', ['cancel', 'account', 'stop', 'busy', 'expired', 'empty', 'invalid_edit'])
def test_changed_or_cancelled_plan_never_starts(host, change):
    h = host
    p = draft(h)
    if change == 'account':
        h.ctx.current_instance_idx = 2
        h.c.account_changed()
    elif change == 'stop':
        h.run.stop_generation += 1
    elif change == 'busy':
        h.run.is_busy = True
    elif change == 'expired':
        h.c._pending = (*h.c._pending[:3], 0)
        h.c._expire_approval()
    elif change == 'empty':
        for key in selected(p['plan']):
            edit(h, 'toggle', key)
    elif change == 'invalid_edit':
        for action, value in [('add', 'one_dragon'), ('times', True), ('times', 1000), ('mission', 'fake')]:
            assert not h.c.edit_task_plan(p['id'], p['plan']['revision'], action, value)
        h.c.cancel()
    else:
        h.c.approve(p['id'], False)
    h.c.approve(p['id'], True)
    h.submit.assert_not_called()
    h.run.submit_application.assert_not_called()
    if h.c.busy:
        h.c.cancel()
    until(lambda: not h.c.busy)


@pytest.mark.parametrize('args', [
    {'app_ids': ['coffee', 'coffee']}, {'app_ids': ['group_daily']}, {'app_ids': ['unknown']},
    {'app_ids': ['coffee'], 'times': 4}, {'app_ids': ['charge_plan'], 'times': True},
    {'app_ids': ['charge_plan'], 'mission_id': 'fake'}, {'account': 2}, {'app_ids': [1]},
])
def test_invalid_model_plan_cannot_run_or_create_a_confirmation(host, args):
    h = host
    h.model.complete.side_effect = [Reply('', [ToolCall('bad', 'draft_task_plan', json.dumps(args))]), Reply('我再核对一下。')]
    assert h.c.send('帮我安排一下任务')
    until(lambda: not h.c.busy or h.c.pending_approval)
    assert h.c.pending_approval is None
    result = json.loads(next(m['content'] for m in reversed(h.model.complete.call_args_list[-1].args[0]) if m['role'] == 'tool'))
    assert not result['ok'] and result.get('error')
    h.submit.assert_not_called()


def test_missing_config_skips_only_that_row_and_rechecks_before_submit(host):
    h = host
    pending = draft(h)
    h.run.get_application_issues.side_effect = lambda key, *_: [
        ApplicationIssue('missing_plan', '需要选择店员', key)] if key == 'random_play' else []
    h.c.approve(pending['id'], True)
    h.submit.assert_not_called()
    updated = h.c.pending_approval
    assert '跳过' in updated['confirm_text'] and updated['id'] != pending['id']
    h.c.approve(pending['id'], True)
    h.submit.assert_not_called()
    h.c.approve(updated['id'], True)
    until(lambda: not h.c.busy)
    assert 'random_play' in h.submit.call_args.args[0].app_ids


@pytest.mark.parametrize('dark', [False, True])
def test_edit_across_main_and_pet_then_submit_once(host, dark):
    from qfluentwidgets import Theme, setTheme

    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface

    h = host
    setTheme(Theme.DARK if dark else Theme.LIGHT)
    main = RemielleChatInterface(h.c)
    main.resize(1060, 800)
    main.show()
    pet = PetChatWindow(h.c)
    pet.resize(640, 660)
    pet.show()
    try:
        pending = draft(h)
        h.app.processEvents()
        small = pet.page
        for page in (main, small):
            assert page.plan_editor.isVisible() and page.approve_button.isVisible()
            assert page.approve_button.parentWidget() == page.composer
            assert page.input.isHidden() and page.stop_button.isHidden()
            assert page.approve_button.geometry().right() < page.composer.width()
        # 主窗口按下开始，桌宠在松开前改了内容。旧手势不能确认新清单。
        main.approve_button.pressed.emit()
        small.plan_editor.rows['coffee'].check.click()
        main.approve_button.clicked.emit()
        h.submit.assert_not_called()
        assert main.approve_button.isEnabled()
        assert not main.plan_editor.rows['coffee'].check.isChecked()
        main.plan_editor.rows['random_play'].up.click()
        assert selected(h.c.pending_approval['plan']) == ['scratch_card', 'random_play', 'engagement_reward']
        add = small.plan_editor.add
        add.setCurrentIndex(add.findData('charge_plan'))
        assert not main.approve_button.isEnabled()
        picker = main.plan_editor.mission
        target = h.c.task_planner.options(1, {'query': '丁尼'})['missions'][0]
        picker.setCurrentIndex(picker.findData(target['id']))
        small.plan_editor.times.setValue(2)
        h.app.processEvents()
        assert main.plan_editor.times.value() == 2
        assert small.plan_editor.mission.geometry().right() < small.plan_editor.width()
        main.plan_editor.until_empty.click()
        assert not small.plan_editor.times.isEnabled()
        assert main.approve_button.isEnabled() and h.model.complete.call_count == 1
        small.approve_button.click()
        h.c.approve(pending['id'], True)
        until(lambda: not h.c.busy)
        h.submit.assert_called_once()
        assert dict(h.submit.call_args.args[0].configs)['charge_plan'].until_empty
        assert main.input.isVisible() and small.plan_editor.isHidden()
    finally:
        pet.close()
        main.close()
        setTheme(Theme.LIGHT)


def test_temporary_charge_cannot_report_incomplete_count_as_success():
    from zzz_od.application.charge_plan.charge_plan_config import ChargePlanItem
    from zzz_od.application.charge_plan.one_time_charge import OneTimeCharge

    saved = ChargePlanItem(run_times=1, plan_times=10)
    charge = OneTimeCharge(saved, 2)
    charge.add_plan_run_times(charge.plan_list[0])
    assert charge.progress() == (False, '本次刷本 1/2 次')
    charge.add_plan_run_times(charge.plan_list[0])
    assert charge.progress() == (True, '本次刷本 2/2 次')
    assert saved.run_times == 1
    charge = OneTimeCharge(saved, 1, True)
    assert not charge.progress()[0]
    charge.add_plan_run_times(charge.plan_list[0])
    assert charge.progress()[0]
    charge.plan_list[0].skipped = True
    assert not charge.progress()[0]


def test_real_signin_wrapper_and_coffee_never_expand_the_confirmed_scope(host):
    h = host
    h.names['daily_signin'] = '每日签到'
    h.names['hou_hou_bakery'] = '吼吼饼铺'
    group = h.ctx.app_group_manager.get_one_dragon_group_config(1)
    group.app_list[3].app_id = 'daily_signin'
    h.run.is_app_standalone_available = lambda key: key not in ('scratch_card', 'hou_hou_bakery')
    from one_dragon.base.config.yaml_operator import YamlOperator
    from zzz_od.application.coffee.coffee_config import CoffeeConfig
    from zzz_od.application.daily_signin.daily_signin_config import DailySignInConfig

    saved = DailySignInConfig.__new__(DailySignInConfig)
    YamlOperator.__init__(saved)
    coffee = CoffeeConfig.__new__(CoffeeConfig)
    YamlOperator.__init__(coffee)
    coffee.run_charge_plan_afterwards = True
    h.run.get_config.side_effect = lambda key, *_: saved if key == 'daily_signin' else coffee
    pending = draft(h)
    assert selected(pending['plan'])[0] == 'daily_signin'
    assert '吼吼饼铺' in pending['plan']['rows'][0]['name']
    h.c.approve(pending['id'], False)
    until(lambda: not h.c.busy)
    assert not any('"ok": false' in row['content'] for row in h.c.messages)
    pending = draft(h, '这次只去刮刮卡和喝咖啡', {'app_ids': ['daily_signin', 'coffee']})
    h.c.approve(pending['id'], True)
    until(lambda: not h.c.busy)
    configs = dict(h.submit.call_args.args[0].configs)
    assert configs['daily_signin'].selected_sign == 'scratch_card'
    assert not configs['coffee'].run_charge_plan_afterwards
    assert coffee.run_charge_plan_afterwards and saved.selected_sign == 'hou_hou_bakery'
    assert configs['daily_signin'].file_path is configs['coffee'].file_path is None


def test_rejected_plan_cannot_be_replayed_by_another_tool(host):
    h = host
    h.model.complete.side_effect = [
        Reply('', [ToolCall('one', 'draft_task_plan', '{}')]),
        Reply('', [ToolCall('two', 'start_task', '{"app_id":"coffee"}')]),
        Reply('未启动。')]
    assert h.c.send('帮我做日常')
    until(lambda: h.c.pending_approval)
    h.c.approve(h.c.pending_approval['id'], False)
    until(lambda: not h.c.busy)
    h.submit.assert_not_called()
    h.run.submit_application.assert_not_called()
    assert h.c.pending_approval is None


def test_glass_honours_accessibility_and_reuses_its_cached_layer(host, monkeypatch):
    from zzz_od.gui.widgets import remielle_visual_preferences as prefs
    from zzz_od.gui.widgets.chat_glass_bar import ChatGlassBar

    monkeypatch.setattr(prefs, 'increase_contrast', lambda: False)
    monkeypatch.setattr(prefs, 'reduce_transparency', lambda: False)
    monkeypatch.setattr(prefs, 'reduce_motion', lambda: True)
    bar = ChatGlassBar(None)
    bar.resize(460, 82)
    bar.show()
    host.app.processEvents()
    try:
        assert not bar.solid and not bar.follows_pointer
        bar.grab()
        cached = bar._layer.cacheKey()
        bar.grab()
        assert cached == bar._layer.cacheKey()
        monkeypatch.setattr(prefs, 'reduce_motion', lambda: False)
        monkeypatch.setattr(prefs, 'reduce_transparency', lambda: True)
        bar.refresh_material()
        bar.grab()
        assert bar.solid and not bar.follows_pointer and cached != bar._layer.cacheKey()
        monkeypatch.setattr(prefs, 'reduce_transparency', lambda: False)
        monkeypatch.setattr(prefs, 'increase_contrast', lambda: True)
        bar.refresh_material()
        assert bar.solid and not bar.follows_pointer
    finally:
        bar.close()


def test_busy_can_retry_only_with_new_confirmation_and_same_choices(host):
    h = host
    previous = draft(h)
    edit(h, 'toggle', 'coffee')
    h.run.is_busy = True
    h.c.approve(previous['id'], True)
    pending = h.c.pending_approval
    assert pending['id'] != previous['id'] and '已有任务' in pending['warning']
    h.run.is_busy = False
    h.c.approve(previous['id'], True)
    h.submit.assert_not_called()
    h.c.approve(pending['id'], True)
    until(lambda: not h.c.busy)
    assert 'coffee' not in h.submit.call_args.args[0].app_ids


def test_explicit_exclusions_override_model_and_do_not_change_daily(host):
    h = host
    h.model.complete.side_effect = [Reply('好。')]
    h.c.send('我认为的日常就是先开录像店，再喝咖啡，最后领活跃度奖励')
    until(lambda: not h.c.busy)
    assert h.c.task_planner.options(1, {})['daily_ids'] == ['random_play', 'coffee', 'engagement_reward']
    pending = draft(h, '今天做日常，不喝咖啡', {'app_ids': ['random_play', 'coffee', 'engagement_reward']})
    assert selected(pending['plan']) == ['random_play', 'engagement_reward']
    h.c.approve(pending['id'], False)
    until(lambda: not h.c.busy)
    assert selected(draft(h)['plan']) == ['random_play', 'coffee', 'engagement_reward']


def test_daily_statement_keeps_real_material_and_repeat_count(host):
    h = host
    h.model.complete.side_effect = [Reply('好。')]
    assert h.c.send('以后我的日常就是喝咖啡，刷两次丁尼，再领活跃度奖励')
    until(lambda: not h.c.busy)
    view = draft(h)['plan']
    assert selected(view) == ['coffee', 'charge_plan', 'engagement_reward']
    assert view['times'] == 2 and '丁尼' in view['mission_label']
    assert not view['until_empty'] and view['can_start']
    h.submit.assert_not_called()


def test_question_about_daily_is_not_saved(host):
    h = host
    h.model.complete.side_effect = [Reply('我先帮你查。')]
    assert h.c.send('日常任务要怎么刷体力')
    until(lambda: not h.c.busy)
    assert not h.c.memory_snapshot()['entries']


def test_invalid_mission_can_be_corrected_once_before_review(host):
    h = host
    mission = h.c.task_planner.options(1, {'query': '丁尼'})['missions'][0]
    args = {'app_ids': ['charge_plan'], 'mission_id': 'guessed', 'times': 2}
    h.model.complete.side_effect = [
        Reply('', [ToolCall('bad', 'draft_task_plan', json.dumps(args))]),
        Reply('', [ToolCall('query', 'get_task_options', '{"query":"丁尼"}')]),
        Reply('', [ToolCall('fix', 'draft_task_plan', json.dumps({**args, 'mission_id': mission['id']}))]),
        Reply('', [ToolCall('replay', 'draft_task_plan', '{"app_ids":["coffee"]}')]),
        Reply('收到。'),
    ]
    assert h.c.send('帮我刷两次丁尼')
    until(lambda: h.c.pending_approval or not h.c.busy)
    pending = h.c.pending_approval
    assert pending and pending['plan']['mission_id'] == mission['id']
    h.submit.assert_not_called()
    h.c.approve(pending['id'], True)
    until(lambda: not h.c.busy or h.c.pending_approval)
    assert not h.c.busy and h.c.pending_approval is None
    h.submit.assert_called_once()
    assert h.submit.call_args.args[0].app_ids == ('charge_plan',)
    results = [json.loads(m['content']) for m in h.model.complete.call_args_list[-1].args[0] if m['role'] == 'tool']
    assert results[0]['state'] == 'invalid_plan' and results[0]['can_correct']
    assert results[2]['state'] == 'accepted' and not results[3]['ok']


def test_correction_is_bounded_and_cannot_switch_to_another_start_tool(host):
    h = host
    h.model.complete.side_effect = [
        Reply('', [ToolCall('bad', 'draft_task_plan', '{"app_ids":["fake"]}')]),
        Reply('', [ToolCall('start', 'start_task', '{"app_id":"coffee"}')]),
        Reply('', [ToolCall('bad2', 'draft_task_plan', '{"app_ids":["unknown"]}')]),
        Reply('', [ToolCall('extra', 'draft_task_plan', '{"app_ids":["coffee"]}')]),
        Reply('没有启动。'),
    ]
    assert h.c.send('帮我安排喝咖啡')
    until(lambda: h.c.pending_approval or not h.c.busy)
    assert not h.c.pending_approval
    results = [json.loads(m['content']) for m in h.model.complete.call_args_list[-1].args[0] if m['role'] == 'tool']
    assert len(results) == 4 and not any(row['ok'] for row in results)
    assert results[0]['can_correct'] and not results[2]['can_correct']
    h.submit.assert_not_called()


@pytest.mark.parametrize('text', [
    '今天帮我做日常，不喝咖啡', '今天日常，咖啡先别喝', '今天做日常，跳过咖啡和刮刮卡',
])
def test_daily_negative_only_keeps_remembered_mission_and_limits(host, text):
    h = host
    h.model.complete.side_effect = [Reply('好。')]
    assert h.c.send('以后我的日常就是喝咖啡，刷十二次丁尼，再领活跃度奖励')
    until(lambda: not h.c.busy)
    pending = draft(h, text, {'app_ids': ['coffee', 'notorious_hunt', 'charge_plan'], 'until_empty': True})
    plan = pending['plan']
    assert selected(plan) == ['charge_plan', 'engagement_reward']
    assert '丁尼' in plan['mission_label'] and plan['times'] == 12 and not plan['until_empty']
    h.c.approve(pending['id'], False)
    until(lambda: not h.c.busy)
    assert selected(draft(h)['plan']) == ['coffee', 'charge_plan', 'engagement_reward']
    h.submit.assert_not_called()


@pytest.mark.parametrize('count, expected', [
    ('九十九', 99), ('二十', 20), ('十一', 11), ('十二', 12), ('2', 2), ('两', 2),
    ('零', None), ('0', None), ('一百一十二', None), ('123', None), ('1.5', None), ('一到三', None), ('2~4', None),
])
def test_remembered_count_never_uses_the_last_digit_of_an_invalid_number(count, expected):
    from zzz_od.ai.task_plan import remembered_mission

    actual = remembered_mission(f'每天刷{count}次丁尼', {'key': '材料 · 丁尼'})
    assert actual == (('key', expected) if expected else ('', 1))


def test_daily_no_energy_overrides_explicit_model_target(host):
    h = host
    mission = h.c.task_planner.options(1, {'query': '丁尼'})['missions'][0]
    plan = draft(h, '日常照旧，体力先别刷', {
        'app_ids': ['coffee', 'charge_plan'], 'mission_id': mission['id'], 'until_empty': True})['plan']
    assert selected(plan) == ['scratch_card', 'coffee', 'random_play', 'engagement_reward']
    assert not plan['until_empty'] and not plan['mission_id'] and plan['can_start']
    h.submit.assert_not_called()


@pytest.mark.parametrize('text', ['今天日常照旧', '帮我把日常跑一下', '按老样子做日常'])
def test_daily_as_usual_cannot_add_extra_tasks(host, text):
    h = host
    plan = draft(h, text, {'app_ids': ['notorious_hunt']})['plan']
    assert selected(plan) == ['scratch_card', 'coffee', 'random_play', 'engagement_reward']
    h.submit.assert_not_called()


def test_exclusion_ends_before_the_next_positive_clause(host):
    from zzz_od.ai.task_plan import daily_scope

    assert daily_scope('今天做日常，咖啡先别喝，录像店照常', host.names) == (False, {'coffee'})
    assert daily_scope('不做日常，只喝咖啡', host.names) == (False, set())
    assert daily_scope('做日常，不喝咖啡也不开录像店', host.names) == (True, {'coffee', 'random_play'})
