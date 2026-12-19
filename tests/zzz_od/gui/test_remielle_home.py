"""总览真实记录汇总与启动保护的离线 Qt 回归测试。"""
import locale
import os
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QStackedWidget, QWidget
from qfluentwidgets import CaptionLabel, Theme, qconfig, setTheme

from one_dragon.base.operation.application_run_record import AppRunRecordPeriod
from zzz_od.gui.view.home import remielle_home_interface as home
from zzz_od.gui.widgets import remielle_mascot as mascot


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def page(app, monkeypatch):
    monkeypatch.setattr(home, 'check_pre_flight', lambda ctx: [])
    records = {
        'daily': SimpleNamespace(run_status_under_now=1, run_status=1,
                                record_period=AppRunRecordPeriod.DAILY, run_time_float=10),
        'weekly': SimpleNamespace(run_status_under_now=1, run_status=1,
                                 record_period=AppRunRecordPeriod.WEEKLY, run_time_float=20),
        'charge_plan': SimpleNamespace(get_estimated_charge_power=lambda: -1),
    }
    ctx = SimpleNamespace(
        ready_for_application=True,
        run_context=SimpleNamespace(is_busy=False, stop_generation=0, run_status_text='未运行',
                                    get_run_record=lambda app_id, idx: records.get(app_id)),
        one_dragon_config=SimpleNamespace(current_active_instance=SimpleNamespace(name='测试账号')),
        current_instance_idx=0,
        app_group_manager=SimpleNamespace(get_one_dragon_group_config=lambda idx: SimpleNamespace(app_list=[
            SimpleNamespace(app_id='daily', app_name='每日任务', enabled=True),
            SimpleNamespace(app_id='weekly', app_name='每周任务', enabled=True),
            SimpleNamespace(app_id='disabled', app_name='禁用任务', enabled=False),
        ])),
        signal=SimpleNamespace(start_onedragon=False),
    )
    window = QWidget()
    window.stackedWidget = QStackedWidget(window)
    window.switchTo = Mock()
    window.schedule_controller = SimpleNamespace(overview_summary=lambda: {
        'next_run': datetime(2026, 12, 2, 10), 'next_name': '早间计划'})
    widget = home.RemielleHomeInterface(ctx, window)
    yield widget
    widget.close()
    window.close()


def test_daily_count_excludes_weekly_and_disabled_and_unknown_charge(page):
    page.refresh_status()
    assert page.stats[1].value.text() == '1 / 1'
    assert page.stats[2].value.text() == '未知'
    assert '禁用任务' not in page.plan_text.text()
    assert page.stats[3].note.text() == '早间计划'
    assert '每周任务' in page.last_text.text()


def test_home_shows_real_miyoushe_energy_roster_and_gacha(page, tmp_path, app):
    from threading import Event

    from zzz_od.gui.services.miyoushe_controller import MiyousheController
    from zzz_od.miyoushe.models import Credentials, Role
    from zzz_od.miyoushe.service import MiyousheService
    from zzz_od.miyoushe.store import MiyousheStore

    api = Mock()
    api.prepare_notes_credentials.side_effect = lambda auth, cancel, force=False: auth
    api.dashboard.return_value = {'sections': {
        'profile': {'ok': True, 'data': {'active_days': 123, 'achievements': 456, 'agent_count': 34, 'bangboo_count': 21}},
        'agents': {'ok': True, 'data': [{'id': 1011, 'name': '安比', 'level': 60, 'rarity': 'A'}]},
        'notes': {'ok': True, 'data': {'energy': {'current': 180, 'maximum': 240},
                                      'engagement': {'current': 400, 'maximum': 400}}},
        'gacha': {'ok': True, 'data': {'pools': {'GACHA_TYPE_WEAPON_UP': {'ok': True, 'data': {
            'complete': False, 'records': [{'id': '123', 'name': '深海访客', 'item_type': '音擎', 'rarity': 'S',
                                            'time': '2026-12-05T10:00:00+08:00'}]}}}}}}}
    svc = MiyousheService(MiyousheStore(tmp_path), api)
    svc.bind(0, Credentials('123456', 'a' * 32, {'ltuid': '123456', 'ltoken': 'private'}),
             [Role('100000001', 'prod_gf_cn', '测试角色', '官服', 60)])
    assert svc.query(0, 'get_miyoushe_dashboard', {}, Event())['ok']
    controller = MiyousheController(svc, 0)
    try:
        page._apply_layout(1100)
        page.set_miyoushe_controller(controller)
        assert page.local_status.parentWidget() is page.side
        page.refresh_status()
        assert page.stats[2].value.text() == '180 / 240'
        assert '米游社' in page.stats[2].note.text()
        assert '测试角色' in page.miyoushe_card.profile.text()
        assert page.stats[0].value.text() == '测试角色'
        assert page.miyoushe_card.agent_gallery.tiles[0].picture.accessibleName() == '安比图片'
        assert '深海访客' in page.miyoushe_card.gacha.text()
        assert '400/400' in page.miyoushe_card.daily.text()
        page.miyoushe_card.gacha_button.click()
        app.processEvents()
        dialog = page._miyoushe_dialog
        assert dialog.isVisible() and dialog.panel.records.category.currentData() == 'gacha'
        assert dialog.panel.records.pool.currentData() == 'GACHA_TYPE_WEAPON_UP'
        assert dialog.panel.records.table.item(0, 1).text() == '深海访客'
        dialog.close()
        page.miyoushe_card.roster_button.click()
        app.processEvents()
        assert page._miyoushe_dialog is dialog and dialog.panel.records.category.currentData() == 'agents'
        assert dialog.panel.records.table.item(0, 0).text() == '安比'
        dialog.close()
        api.dashboard.assert_called_once()
        page.ctx.current_instance_idx = 1
        page.ctx.one_dragon_config.current_active_instance.name = '新账号'
        page.refresh_status()
        assert page.miyoushe_card.profile.text() == '新账号'
        assert page.local_status.parentWidget() is page.game_column
        assert not page.miyoushe_card.agent_gallery.tiles
        assert page.miyoushe_card.gacha_title.isHidden() and page.miyoushe_card.daily.isHidden()
        assert not page.miyoushe_card.daily.metrics['engagement'][2].text()
        assert page.stats[2].isHidden() and not page.stats[2].note.toolTip()
        assert page.stats[2].progress.value() == 0
        controller.account_changed(1)
        assert '测试角色' not in page.miyoushe_card.profile.text()
        assert page.stats[2].value.text() == '未知'
    finally:
        controller.shutdown()


@pytest.mark.parametrize(('moment', 'expected'), [
    (datetime(2026, 1, 2, 12), '01 月 02 日'),
    (datetime(2026, 12, 31, 12), '12 月 31 日'),
])
def test_home_date_works_under_ascii_system_locale(app, request, monkeypatch, moment, expected):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    monkeypatch.setattr(home, 'datetime', FixedDatetime)
    previous = locale.setlocale(locale.LC_ALL)
    try:
        # 英文 Windows 的格式字符串不能包含系统代码页无法编码的汉字。
        locale.setlocale(locale.LC_ALL, 'C')
        widget = request.getfixturevalue('page')
        assert expected in [label.text() for label in widget.view.findChildren(CaptionLabel)]
    finally:
        locale.setlocale(locale.LC_ALL, previous)


def test_theme_switch_keeps_real_rows_values_and_user_accent(page, app):
    page.refresh_status()
    page.resize(1000, 840)
    page.show()
    rows = page.plan_rows.copy()
    values = [stat.value.text() for stat in page.stats]
    accent = qconfig.themeColor.value.name()
    original_theme = qconfig.theme
    try:
        for theme in (Theme.LIGHT, Theme.DARK, Theme.LIGHT):
            setTheme(theme)
            app.processEvents()
            assert not page.grab().isNull()
            assert [stat.value.text() for stat in page.stats] == values
            assert all(page.plan_rows[key] is row for key, row in rows.items())
            assert qconfig.themeColor.value.name() == accent
    finally:
        setTheme(original_theme)


def test_plan_status_update_preserves_row_and_updates_accessible_content(page):
    page.refresh_status()
    daily = page.plan_rows['daily']
    weekly = page.plan_rows['weekly']
    page.ctx.run_context.get_run_record('daily', 0).run_status_under_now = 2
    page.refresh_status()
    assert page.plan_rows['daily'] is daily
    assert page.plan_rows['weekly'] is weekly
    assert daily.status_label.text() == '失败'
    assert '失败' in daily.accessibleName()
    assert '失败' in daily.toolTip()


def test_home_only_pending_filter_tracks_new_results_without_mutating_selection(page):
    page.refresh_status()
    row = page.plan_rows['daily']
    page.pending_only.click()
    assert row.isHidden() and not page.filtered_empty.isHidden()
    page.ctx.run_context.get_run_record('daily', 0).run_status_under_now = 2
    page.refresh_status()
    assert not row.isHidden() and page.filtered_empty.isHidden()
    assert page.plan_rows['daily'] is row
    page.pending_only.click()
    assert all(not item.isHidden() for item in page.plan_rows.values())
    assert page.miyoushe_card.profile.text() == '测试账号'
    assert page.miyoushe_card.metric_strip.isHidden()
    page.window().switchTo.assert_not_called()


def test_busy_cannot_start(page, monkeypatch):
    page.ctx.run_context.is_busy = True
    monkeypatch.setattr(page, 'show_info_bar', Mock())
    page._start_one_dragon()
    assert not page.ctx.signal.start_onedragon
    page.main_window.switchTo.assert_not_called()


def test_home_repairs_path_in_account_settings_and_returns_without_starting(page, monkeypatch):
    window = page.main_window
    window.stackedWidget.addWidget(page)
    accounts = QWidget()
    accounts.setObjectName('app_accounts_interface')
    accounts.stacked_widget = QStackedWidget(accounts)
    for route in ('miyoushe_account_interface', 'setting_instance_interface'):
        child = QWidget()
        child.setObjectName(route)
        accounts.stacked_widget.addWidget(child)
    window.stackedWidget.addWidget(accounts)
    window.switchTo = window.stackedWidget.setCurrentWidget
    page.miyoushe_card.open_button.click()
    assert window.stackedWidget.currentWidget() is accounts
    window.switchTo(page)
    missing = [('缺少路径', 'app_accounts_interface', 'setting_instance_interface')]
    monkeypatch.setattr(home, 'check_pre_flight', lambda ctx: missing)
    page.refresh_status()
    assert not page.configure_button.isHidden()
    page.configure_button.click()
    assert window.stackedWidget.currentWidget() is accounts
    assert accounts.stacked_widget.currentWidget().objectName() == 'setting_instance_interface'
    missing.clear()
    window._preparation_return_bar.return_button.click()
    assert window.stackedWidget.currentWidget() is page
    page.refresh_status()
    assert page.configure_button.isHidden() and page.checks_text.text() == '基础配置已就绪'
    assert not page.ctx.signal.start_onedragon


@pytest.mark.parametrize('change', ['none', 'account', 'busy', 'generation', 'cancel'])
def test_home_opens_only_selected_missing_task_if_still_idle(page, monkeypatch, change):
    run = page.ctx.run_context
    run.get_application_issues = lambda app_id, *_: [home.ApplicationIssue('missing_plan', '没有计划', app_id)]
    opened = Mock(return_value=True)
    monkeypatch.setattr(home, 'open_preparation_issue', opened)
    monkeypatch.setattr(page, 'show_info_bar', Mock())

    def choose():
        if change == 'account':
            page.ctx.current_instance_idx += 1
        elif change == 'busy':
            run.is_busy = True
        elif change == 'generation':
            run.stop_generation += 1
        return home.PreFlightAction.CANCEL if change == 'cancel' else home.PreFlightAction.CONFIGURE

    dialog = SimpleNamespace(cancelButton=Mock(), exec=choose, selected_issue_index=1)
    factory = Mock(return_value=dialog)
    monkeypatch.setattr(home, 'PreFlightCheckDialog', factory)
    page.refresh_status()
    page.configure_button.click()
    assert factory.call_args.args[0] == ['每日任务：没有计划', '每周任务：没有计划']
    if change == 'none':
        assert opened.call_count == 1 and opened.call_args.args[2].app_id == 'weekly'
    else:
        opened.assert_not_called()
    assert not page.ctx.signal.start_onedragon


def test_preflight_cancel_cannot_start(page, monkeypatch):
    monkeypatch.setattr(home, 'check_pre_flight', lambda ctx: [('缺少路径', 'settings', None)])
    dialog = SimpleNamespace(cancelButton=Mock(), exec=lambda: False)
    monkeypatch.setattr(home, 'PreFlightCheckDialog', lambda issues, parent: dialog)
    page._start_one_dragon()
    assert not page.ctx.signal.start_onedragon
    page.main_window.switchTo.assert_not_called()


def test_missing_run_page_clears_start_request(page, monkeypatch):
    monkeypatch.setattr(page, 'show_info_bar', Mock())
    page._start_one_dragon()
    assert not page.ctx.signal.start_onedragon


def test_narrow_layout_reflows_and_timer_stops(page):
    page._apply_layout(700)
    assert page.bottom.direction() == home.QBoxLayout.Direction.TopToBottom
    assert page.bottom.itemAt(0).widget() is page.game_column
    assert page.stats_grid.itemAtPosition(0, 0).widget() is page.stats[1]
    page.on_interface_shown()
    assert page.timer.isActive()
    page.on_interface_hidden()
    assert not page.timer.isActive()


def test_progress_uses_records_and_hides_unknown_or_failed_sources(page):
    page.refresh_status()
    assert page.stats[1].progress.value() == 100
    assert not page.stats[1].progress.isHidden()
    assert page.stats[2].progress.isHidden()
    original = page.ctx.run_context.get_run_record
    page.ctx.run_context.get_run_record = lambda app_id, idx: (
        SimpleNamespace(get_estimated_charge_power=lambda: 300) if app_id == 'charge_plan'
        else original(app_id, idx))
    page.refresh_status()
    # 本地估算即使有记录，也不填充为主页米游社实时数据。
    assert page.stats[2].value.text() == '未知'
    assert page.stats[2].progress.isHidden()
    page.ctx.run_context.get_run_record = Mock(side_effect=RuntimeError('无法读取记录'))
    page.refresh_status()
    assert page.stats[1].progress.isHidden()
    assert page.stats[2].progress.isHidden()


def test_mascot_preserves_original_gifs_and_click_cycle(page):
    widget = page.mascot
    assert widget.pose_count == 6
    assert all(path.parent.name == 'official' for path in widget._poses)
    assert widget._movie.isValid()
    original = widget.current_pose()
    for _ in range(mascot.CLICKS_PER_SWITCH):
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    assert widget.current_pose() == (original + 1) % widget.pose_count
    assert widget._movie.isValid()


def test_initializing_does_not_create_empty_group_cache(page):
    page.refresh_status()
    assert page.plan_text.isHidden()
    page.ctx.ready_for_application = False
    page.ctx.app_group_manager.get_one_dragon_group_config = Mock(side_effect=AssertionError('不应读取'))
    page.refresh_status()
    assert '初始化' in page.status_label.text()
    assert not page.plan_text.isHidden()
    assert not page.start_button.isEnabled()
    page.ctx.app_group_manager.get_one_dragon_group_config.assert_not_called()


def test_unbound_and_configuration_error_after_a_successful_load(page):
    page.refresh_status()
    assert page.miyoushe_card.roster_title.isHidden() and page.stats[2].isHidden()
    assert page.miyoushe_card.open_button.text() == '连接米游社'
    page.ctx.app_group_manager.get_one_dragon_group_config = Mock(side_effect=OSError('暂不可读'))
    page.refresh_status()
    assert not page.plan_text.isHidden() and '不可用' in page.plan_text.text()
    assert not page.plan_rows and page.filtered_empty.isHidden()


def test_record_error_does_not_hide_charge_or_schedule(page):
    def get_record(app_id, idx):
        if app_id == 'charge_plan':
            return SimpleNamespace(get_estimated_charge_power=lambda: 123)
        raise Exception('记录读取失败')

    page.ctx.run_context.get_run_record = get_record
    page.refresh_status()
    assert page.stats[2].value.text() == '未知'
    assert page.stats[3].note.text() == '早间计划'
    assert '不可用' in page.plan_text.text()


def test_latest_record_includes_now_disabled_task(page):
    original = page.ctx.run_context.get_run_record
    page.ctx.run_context.get_run_record = lambda app_id, idx: (
        SimpleNamespace(run_status_under_now=1, run_status=1,
                        record_period=AppRunRecordPeriod.DAILY, run_time_float=30)
        if app_id == 'disabled' else original(app_id, idx)
    )
    page.refresh_status()
    assert '禁用任务' in page.last_text.text()
    assert page.stats[1].value.text() == '1 / 1'


def test_plan_row_keeps_status_visible_and_full_row_navigates(page, monkeypatch):
    page._set_plan_rows([('long', '一个很长的任务名称' * 12, '已完成', 1)])
    row = page.plan_rows['long']
    row.resize(280, 36)
    row.show()
    QApplication.processEvents()
    assert row.name_label.width() < row.name_label.fontMetrics().horizontalAdvance(row._name)
    assert row.status_label.text() == '已完成'
    assert row.status_label.geometry().right() <= row.width()
    opened = Mock()
    monkeypatch.setattr(page, '_open_task', opened)
    QTest.mouseClick(row.name_label, Qt.MouseButton.LeftButton)
    opened.assert_called_once_with('long')
    row.setFocus()
    QTest.keyClick(row, Qt.Key.Key_Space)
    assert opened.call_count == 2


def test_active_run_entry_and_unknown_name_do_not_start_again(page, monkeypatch):
    page.ctx.one_dragon_config.current_active_instance.name = '01'
    page.ctx.run_context.is_busy = True
    page.refresh_status()
    assert '01' not in page.greeting.text()
    assert page.start_button.isHidden() and not page.monitor_button.isHidden()
    opened = Mock()
    monkeypatch.setattr(page, 'navigate', opened)
    page.monitor_button.click()
    opened.assert_called_once_with('one_dragon_interface')
    assert not page.ctx.signal.start_onedragon
    page.ctx.run_context.is_busy = False
    page.refresh_status()
    assert not page.start_button.isHidden() and page.monitor_button.isHidden()


def test_route_filter_preserves_stop_position_and_chat_opens(page, monkeypatch):
    page._set_plan_rows([('a', '完成', '已完成', 1), ('b', '待办', '待运行', 0)])
    page.pending_only.setChecked(True)
    assert page.plan_rows['a'].isHidden()
    assert page.plan_rows['b'].stop._stop == (2, True, True)
    page.pending_only.setChecked(False)
    assert page.plan_rows['b'].stop._stop == (2, False, True)
    opened = Mock()
    monkeypatch.setattr(page, 'navigate', opened)
    page.chat_button.click()
    opened.assert_called_once_with('chat_interface')


def test_default_width_keeps_the_four_note_values_aligned(page, app):
    page._has_profile = True
    page._apply_layout(1026)
    assert page.bottom.direction() == home.QBoxLayout.Direction.RightToLeft
    page.stats[2].value.setText('180 / 240')
    page.stats[2].show()
    daily = page.miyoushe_card.daily
    daily.set_notes({
        'engagement': {'current': 300, 'maximum': 400},
        'bounty_commission': {'current': 1, 'maximum': 4},
        'weekly_task': {'current': 2, 'maximum': 3},
    }, False)
    daily.show()
    panel = page.miyoushe_card
    panel.setParent(None)
    try:
        panel.resize(548, 600)
        panel.show()
        app.processEvents()
        assert daily._columns == 3
        assert daily.metrics['weekly_task'][0].y() == daily.metrics['engagement'][0].y()
        panel.resize(440, 600)
        app.processEvents()
        assert panel.notes_row.direction() == home.QBoxLayout.Direction.TopToBottom
    finally:
        panel.close()
        panel.setParent(page.side)
