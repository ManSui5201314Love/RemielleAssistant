"""运行页、工具入口与设置分发的离线回归测试。"""
import logging
import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication, QStackedWidget, QWidget

from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_context import (
    RunFinishReason,
)
from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult,
    TaskOutcome,
)
from one_dragon.base.operation.context_event_bus import ContextEventBus
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon_qt.services.app_setting.app_setting_manager import AppSettingManager
from one_dragon_qt.view.one_dragon.one_dragon_run_interface import OneDragonRunInterface
from zzz_od.gui.view.one_dragon import remielle_run_interface as run_view
from zzz_od.gui.view.one_dragon.remielle_run_interface import RemielleRunInterface
from zzz_od.gui.view.remielle_tools_interface import RemielleToolsInterface


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def run_page(app, monkeypatch):
    bus = ContextEventBus()
    keyboard = ContextEventBus()
    run = SimpleNamespace(
        event_bus=bus, is_busy=False, is_context_stop=True,
        is_context_running=False, is_context_pause=False,
        run_status_text='未运行', current_app_id=None, last_run_result=None,
        stop_running=Mock(), switch_context_pause_and_run=Mock(),
        get_group_issues=Mock(return_value=[]), get_application_name=Mock(return_value='体力计划'),
        is_app_registered=Mock(return_value=True),
        stop_generation=0, monitor_tasks=Mock(return_value=()),
    )
    ctx = SimpleNamespace(
        ready_for_application=True, run_context=run, current_instance_idx=1,
        key_start_running='f9', key_stop_running='f10',
        listen_event=keyboard.listen_event, unlisten_all_event=keyboard.unlisten_all_event,
        notify_config=SimpleNamespace(get_prop_adapter=Mock()),
        one_dragon_config=SimpleNamespace(instance_run='current', after_done='none'),
        signal=SimpleNamespace(start_onedragon=False),
        app_group_manager=SimpleNamespace(get_one_dragon_group_config=Mock(return_value=SimpleNamespace(app_list=[
            SimpleNamespace(app_id='disabled', app_name='已停用', enabled=False),
            SimpleNamespace(app_id='coffee', app_name='咖啡店', enabled=True),
        ]))),
    )

    def options(page):
        page.notify_switch = SimpleNamespace(init_with_adapter=Mock())
        page.instance_run_opt = SimpleNamespace(blockSignals=Mock(), setValue=Mock(), setVisible=Mock())
        page.after_done_opt = SimpleNamespace(setValue=Mock())
        return QWidget()

    monkeypatch.setattr(OneDragonRunInterface, 'get_widget_at_top', options)
    monkeypatch.setattr(run_view, 'check_pre_flight', lambda ctx: [], raising=False)
    window = QWidget()
    page = RemielleRunInterface(ctx, window)
    page.on_interface_shown()
    page.app_runner.start = Mock()
    page.show_info_bar = Mock()
    yield page
    page.on_interface_hidden()
    page.close()
    window.close()


def test_run_options_expand_without_replacing_original_values(run_page):
    assert run_page.options_widget.isHidden()
    run_page.options_button.click()
    assert not run_page.options_widget.isHidden()
    run_page.options_button.click()
    assert run_page.options_widget.isHidden()
    run_page.instance_run_opt.setValue.assert_called_with('current')
    run_page.after_done_opt.setValue.assert_called_with('none')


def test_run_page_blocks_start_before_initialization_and_during_global_busy(run_page):
    run_page.ctx.ready_for_application = False
    run_page.run_app()
    run_page.on_context_state_changed()
    assert not run_page.start_btn.isEnabled()
    run_page.ctx.ready_for_application = True
    run_page.ctx.run_context.is_busy = True
    run_page.run_app()
    run_page.app_runner.start.assert_not_called()


@pytest.mark.parametrize('choice', [0, 1, 2])
def test_run_preparation_offers_configure_skip_or_cancel_before_start(run_page, monkeypatch, choice):
    issue = ApplicationIssue('missing_plan', '尚未添加计划', 'charge_plan')
    run_page.ctx.run_context.get_group_issues.return_value = [issue]
    dialog = Mock(exec=Mock(return_value=choice))
    constructor = Mock(return_value=dialog)
    monkeypatch.setattr(run_view, 'PreFlightCheckDialog', constructor, raising=False)
    navigate = Mock()
    monkeypatch.setattr(run_page, '_open_preparation_issue', navigate, raising=False)
    run_page.run_app()
    constructor.assert_called_once()
    assert '体力计划' in constructor.call_args.args[0][0]
    assert '尚未添加计划' in constructor.call_args.args[0][0]
    assert constructor.call_args.kwargs['allow_skip'] is True
    assert run_page.app_runner.start.called == (choice == 2)
    assert navigate.called == (choice == 1)


@pytest.mark.parametrize('change', ['account', 'busy', 'stop', 'reentry'])
def test_preparation_dialog_cannot_start_after_context_changes(run_page, monkeypatch, change):
    run = run_page.ctx.run_context
    run.get_group_issues.return_value = [ApplicationIssue('missing_plan', '尚未添加计划', 'charge_plan')]
    def decide():
        if change == 'account':
            run_page.ctx.current_instance_idx = 2
        elif change == 'busy':
            run.is_busy = True
        elif change == 'stop':
            run.stop_generation += 1
        else:
            run_page.run_app()
        return 2
    constructor = Mock(return_value=Mock(exec=Mock(side_effect=decide)))
    monkeypatch.setattr(run_view, 'PreFlightCheckDialog', constructor, raising=False)
    run_page.run_app()
    constructor.assert_called_once()
    assert run_page.app_runner.start.called == (change == 'reentry')


def test_common_missing_prerequisite_cannot_be_bypassed_by_skip_choice(run_page, monkeypatch):
    monkeypatch.setattr(run_view, 'check_pre_flight', lambda ctx: [('未设置游戏路径', 'app_accounts_interface', None)], raising=False)
    constructor = Mock(return_value=Mock(exec=Mock(return_value=2)))
    monkeypatch.setattr(run_view, 'PreFlightCheckDialog', constructor, raising=False)
    run_page.run_app()
    constructor.assert_called_once()
    assert constructor.call_args.kwargs['allow_skip'] is False
    run_page.app_runner.start.assert_not_called()


@pytest.mark.parametrize('change', ['none', 'account', 'stop', 'busy'])
def test_configure_uses_selected_issue_and_guards_state(run_page, monkeypatch, change):
    first = ApplicationIssue('missing_plan', '缺计划', 'charge_plan')
    second = ApplicationIssue('missing_model', '缺模型', 'weekly', 'resource_manager_interface')
    run = run_page.ctx.run_context
    run.get_group_issues.return_value = [first, second]
    def decide():
        if change == 'account':
            run_page.ctx.current_instance_idx = 2
        elif change == 'stop':
            run.stop_generation += 1
        elif change == 'busy':
            run.is_busy = True
        return 1
    monkeypatch.setattr(run_view, 'PreFlightCheckDialog', lambda *a, **kw: SimpleNamespace(
        selected_issue_index=1, exec=decide,
    ))
    run_page._open_preparation_issue = Mock()
    run_page.run_app()
    if change == 'none':
        run_page._open_preparation_issue.assert_called_once_with(second)
    else:
        run_page._open_preparation_issue.assert_not_called()
    run_page.app_runner.start.assert_not_called()


def test_run_result_shows_skipped_configuration_instead_of_unqualified_completion(run_page):
    run = run_page.ctx.run_context
    run.last_run_result = SimpleNamespace(finish_reason=RunFinishReason.COMPLETED)
    run.last_application_result = OperationResult(True, '全部结束；已跳过未配置任务：体力计划（尚未添加计划）',
                                                  {'skipped_instances': [{'instance_idx': 1}]})
    run_page.on_context_state_changed()
    assert '跳过' in run_page.run_detail.text() and '尚未添加计划' in run_page.run_detail.text()


@pytest.mark.parametrize('reason, expected', [(RunFinishReason.STOPPED, '已停止'), (RunFinishReason.NOT_STARTED, '未能启动')])
def test_final_stop_or_not_started_takes_priority_over_a_prior_skip_summary(run_page, reason, expected):
    run = run_page.ctx.run_context
    run.last_run_result = SimpleNamespace(finish_reason=reason)
    run.last_application_result = OperationResult(True, '全部结束；已跳过体力计划', {'skipped_instances': [{}]})
    run_page.on_context_state_changed()
    assert expected in run_page.run_detail.text()


def test_preparation_configure_selects_task_and_opens_existing_setting(run_page):
    window = run_page.window()
    window.stackedWidget = QStackedWidget(window)
    target = QWidget()
    target.setObjectName('tasks_interface')
    target.tasks_page = SimpleNamespace(select_task=Mock(return_value=True), _show_setting=Mock())
    window.stackedWidget.addWidget(target)
    window.switchTo = Mock()
    run_page._open_preparation_issue(ApplicationIssue('missing_plan', '尚未添加计划', 'charge_plan'))
    window.switchTo.assert_called_once_with(target)
    target.tasks_page.select_task.assert_called_once_with('charge_plan')
    target.tasks_page._show_setting.assert_called_once()
    run_page.app_runner.start.assert_not_called()


@pytest.mark.parametrize('choice', ['configure', 'continue', 'cancel'])
def test_real_preparation_dialog_buttons_have_distinct_results_and_scroll(app, choice):
    from zzz_od.gui.dialog.pre_flight_check_dialog import PreFlightCheckDialog
    parent = QWidget()
    parent.resize(1000, 760)
    parent.show()
    dialog = PreFlightCheckDialog([f'任务 {index}：尚未添加计划' for index in range(25)], parent, allow_skip=True)
    dialog.show()
    app.processEvents()
    assert dialog.issue_scroll.verticalScrollBar().maximum() > 0
    assert dialog.widget.height() < parent.height()
    buttons = {'configure': (dialog.yesButton, 1), 'continue': (dialog.continue_button, 2), 'cancel': (dialog.cancelButton, 0)}
    button, expected = buttons[choice]
    finished = QSignalSpy(dialog.finished)
    button.click()
    if finished.count() == 0:
        assert finished.wait(1000)
    assert dialog.result() == expected and not dialog.isVisible()
    parent.close()


def test_stop_uses_shared_queue_controller_or_existing_fallback(run_page):
    window = run_page.window()
    window.schedule_controller = SimpleNamespace(stop_all=Mock())
    run_page._on_stop_clicked()
    window.schedule_controller.stop_all.assert_called_once()
    run_page.ctx.run_context.stop_running.assert_not_called()
    del window.schedule_controller
    run_page._on_stop_clicked()
    run_page.ctx.run_context.stop_running.assert_called_once()


def test_clear_display_also_clears_log_buffer(run_page):
    run_page.log_card.receiver.log_list.append('旧日志')
    run_page.log_card.receiver.new_logs.append('未显示日志')
    run_page.log_card.setPlainText('旧日志')
    run_page._clear_log()
    assert run_page.log_card.toPlainText() == ''
    assert not run_page.log_card.receiver.log_list
    assert not run_page.log_card.receiver.new_logs


def test_tools_reuse_existing_routes_and_report_missing_entry(app):
    window = QWidget()
    window.stackedWidget = QStackedWidget(window)
    window.switchTo = Mock()
    target = QWidget()
    target.setObjectName('predefined_team_interface')
    window.stackedWidget.addWidget(target)
    page = RemielleToolsInterface(SimpleNamespace(env_config=SimpleNamespace(developer_mode=False)), window)
    page.show_info_bar = Mock()
    page.buttons['predefined_team_interface'].click()
    window.switchTo.assert_called_once_with(target)
    page.open_route('removed_plugin')
    page.show_info_bar.assert_called_once()
    window.close()


def test_tools_developer_visibility_and_pip_use_existing_button(app):
    window = QWidget()
    window.pip_btn = SimpleNamespace(active=False, on_click=Mock())
    ctx = SimpleNamespace(env_config=SimpleNamespace(developer_mode=False))
    page = RemielleToolsInterface(ctx, window)
    page.on_interface_shown()
    assert page.buttons['app_devtools_interface'].isHidden()
    page.pip_switch.setChecked(True)
    window.pip_btn.on_click.assert_called_once()
    ctx.env_config.developer_mode = True
    window.pip_btn.active = True
    page.on_interface_shown()
    assert not page.buttons['app_devtools_interface'].parentWidget().isHidden()
    assert page.pip_switch.isChecked()
    assert window.pip_btn.on_click.call_count == 1
    window.close()


def test_inline_dispatch_does_not_open_flyout(app):
    manager = AppSettingManager(SimpleNamespace())
    flyout = SimpleNamespace(show_flyout=Mock())
    manager._app_setting_map['flyout'] = manager._make_flyout_handler(lambda: flyout)
    widget = QWidget()
    assert not manager.show_inline_setting('flyout', widget, 'daily', widget)
    flyout.show_flyout.assert_not_called()
    manager.show_app_setting('flyout', widget, 'daily', widget)
    flyout.show_flyout.assert_called_once()
    widget.close()


def test_inline_dispatch_reports_missing_host_instead_of_false_success(app, monkeypatch):
    manager = AppSettingManager(SimpleNamespace())
    widget = QWidget()
    monkeypatch.setattr(manager, '_find_pivot_navigator', lambda parent: None)
    manager._app_setting_map['inline'] = manager._make_interface_handler(lambda: QWidget)
    assert not manager.show_inline_setting('inline', widget, 'daily', widget)
    assert not manager.show_inline_setting('missing', widget, 'daily', widget)
    widget.close()


def test_monitor_uses_enabled_order_then_live_and_final_snapshot_for_this_account(run_page):
    page = run_page
    items = page.tasks.items
    assert items.count() == 1 and '咖啡店' in items.item(0).text()
    run = page.ctx.run_context
    run.is_busy = True
    run.monitor_tasks.return_value = (TaskOutcome('charge', 1, 'daily', 'running', ''),)
    page.on_context_state_changed()
    assert '执行中' in items.item(0).text()
    run.monitor_tasks.return_value = None
    page.on_context_state_changed()
    assert '执行中' in items.item(0).text()
    run.is_busy = False
    run.monitor_tasks.return_value = ()
    run.last_run_result = ApplicationRunResult(RunFinishReason.COMPLETED, 'daily', 1, 'daily', task_results=(
        TaskOutcome('charge', 1, 'daily', 'skipped', '尚未选择副本'),
        TaskOutcome('unused', 1, 'daily', 'disabled', ''),
    ))
    page.on_context_state_changed()
    assert '未取得成功结果' in page.run_detail.text()
    run.last_run_result.operation_result = OperationResult(True, '完成')
    page.on_context_state_changed()
    assert '没有执行任务' in page.run_detail.text()
    assert items.count() == 1 and '跳过' in items.item(0).text()
    assert page.tasks.detail.text() == '尚未选择副本'
    page.log_card.receiver.new_logs.append('[INFO] 仅限上个账号的日志')
    page.log_card.update_logs()
    page.log_search.setText('上个账号')
    page.ctx.current_instance_idx = 2
    page.on_context_state_changed()
    assert not page.log_card.toPlainText() and not page.log_search.text()
    assert '咖啡店' in items.item(0).text()
    assert '尚未选择副本' not in page.tasks.detail.text() and '上次' not in page.run_detail.text()


def test_log_search_filters_level_and_keeps_literal_text_until_clear(run_page):
    log = run_page.log_card
    log.start()
    for level, text in ((logging.INFO, '失败次数为零'), (logging.WARNING, '<b>活动&通知</b>'), (logging.ERROR, '异常')):
        log.receiver.handle(logging.LogRecord('test', level, '', 0, text, (), None))
    log.update_logs()
    assert '<b>活动&通知</b>' in log.toPlainText()
    assert log.empty.isHidden()
    run_page.warnings.setChecked(True)
    assert '失败次数为零' not in log.toPlainText() and '异常' in log.toPlainText()
    run_page.log_search.setText('通知')
    assert '活动' in log.toPlainText() and '异常' not in log.toPlainText()
    log.pause()
    log.start()
    assert '活动' in log.toPlainText()
    run_page._clear_log()
    run_page.warnings.setChecked(False)
    run_page.log_search.clear()
    assert not log.toPlainText()
    assert not log.empty.isHidden() and '等待' in log.message.text()


def test_log_burst_is_bounded_and_expired_matches_disappear(run_page):
    log = run_page.log_card
    log.receiver.new_logs.extend(['[WARNING] old', '[INFO] first'])
    log.update_logs()
    run_page.warnings.setChecked(True)
    assert 'old' in log.toPlainText()
    log.receiver.new_logs.extend(f'[INFO] line-{i}' for i in range(2000))
    assert len(log.receiver.new_logs) <= 512
    log.update_logs()
    assert not log.toPlainText() and '没有符合' in log.message.text()
    run_page.warnings.setChecked(False)
    assert 'line-1999' in log.toPlainText() and 'line-1500' not in log.toPlainText()
    assert len(log.toPlainText().splitlines()) == log.maximumBlockCount()
