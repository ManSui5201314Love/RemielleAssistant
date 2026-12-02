"""运行页、工具入口与设置分发的离线回归测试。"""
import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication, QStackedWidget, QWidget

from one_dragon.base.operation.context_event_bus import ContextEventBus
from one_dragon_qt.services.app_setting.app_setting_manager import AppSettingManager
from one_dragon_qt.view.one_dragon.one_dragon_run_interface import OneDragonRunInterface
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
    )
    ctx = SimpleNamespace(
        ready_for_application=True, run_context=run, current_instance_idx=1,
        key_start_running='f9', key_stop_running='f10',
        listen_event=keyboard.listen_event, unlisten_all_event=keyboard.unlisten_all_event,
        notify_config=SimpleNamespace(get_prop_adapter=Mock()),
        one_dragon_config=SimpleNamespace(instance_run='current', after_done='none'),
        signal=SimpleNamespace(start_onedragon=False),
        app_group_manager=SimpleNamespace(get_one_dragon_group_config=Mock()),
    )

    def options(page):
        page.notify_switch = SimpleNamespace(init_with_adapter=Mock())
        page.instance_run_opt = SimpleNamespace(blockSignals=Mock(), setValue=Mock(), setVisible=Mock())
        page.after_done_opt = SimpleNamespace(setValue=Mock())
        return QWidget()

    monkeypatch.setattr(OneDragonRunInterface, 'get_widget_at_top', options)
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
