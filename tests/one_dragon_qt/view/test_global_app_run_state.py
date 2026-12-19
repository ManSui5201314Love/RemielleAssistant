"""原运行页对其他入口执行的状态同步与运行权保护。"""

import os
from threading import Thread, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunContextStateEventEnum as State,
)
from one_dragon.base.operation.application_base import ApplicationEventId
from one_dragon.base.operation.context_event_bus import (
    ContextEventBus,
    ContextEventItem,
)
from one_dragon.base.operation.one_dragon_context import ContextKeyboardEventEnum
from one_dragon_qt.view import app_run_interface as base
from one_dragon_qt.view.one_dragon.one_dragon_run_interface import OneDragonRunInterface
from zzz_od.gui.view.battle_assistant import battle_assistant_interface as battle


class FakeLog(QWidget):
    """用轻量日志控件观察生命周期，避免注册真实日志 handler。"""

    def __init__(self) -> None:
        super().__init__()
        self.start = Mock()
        self.pause = Mock()
        self.stop = Mock()


class OneDragonPage(OneDragonRunInterface):
    """保留运行生命周期，替换与本测试无关的设置卡和任务工厂。"""

    def get_left_widget(self) -> QWidget:
        self.app_run_list = QWidget()
        self.app_run_list.update_cards_display = Mock()
        return self.app_run_list

    def get_widget_at_top(self) -> QWidget:
        self.notify_switch = SimpleNamespace(init_with_adapter=Mock())
        self.instance_run_opt = SimpleNamespace(
            blockSignals=Mock(), setValue=Mock(), setVisible=Mock()
        )
        self.after_done_opt = SimpleNamespace(setValue=Mock())
        return QWidget()

    def _refresh_app_config(self) -> None:
        pass


class FakeBattleDisplay(QWidget):
    """保留分栏布局，替换需要真实战斗状态的数据面板。"""

    def __init__(self, ctx: object) -> None:
        super().__init__()
        self.set_update_display = Mock()


class BattlePage(battle.BattleAssistantInterface):
    """测试真实战斗页构造与运行生命周期，不读取个人战斗配置。"""

    def get_widget_at_top(self) -> QWidget:
        return QWidget()

    def _init_config_cards(self) -> None:
        pass

    def _on_background_mode_changed(self, value: bool) -> None:
        pass


@pytest.fixture(scope='module')
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=[base.AppRunInterface, OneDragonPage, BattlePage])
def page(
    app: QApplication, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
):
    monkeypatch.setattr(base, 'LogDisplayCard', FakeLog)
    monkeypatch.setattr(battle, 'TaskDisplay', FakeBattleDisplay)
    monkeypatch.setattr(battle, 'BattleStateDisplay', FakeBattleDisplay)
    bus = ContextEventBus()
    keyboard_bus = ContextEventBus()
    run = SimpleNamespace(
        event_bus=bus,
        is_busy=False,
        is_context_stop=True,
        is_context_running=False,
        is_context_pause=False,
        run_status_text='未运行',
        stop_running=Mock(),
        switch_context_pause_and_run=Mock(),
    )
    ctx = SimpleNamespace(
        run_context=run,
        key_start_running='f9',
        key_stop_running='f10',
        listen_event=keyboard_bus.listen_event,
        unlisten_all_event=keyboard_bus.unlisten_all_event,
        notify_config=SimpleNamespace(get_prop_adapter=Mock()),
        one_dragon_config=SimpleNamespace(instance_run='current', after_done='none'),
        signal=SimpleNamespace(start_onedragon=False),
        battle_assistant_config=SimpleNamespace(background_mode=False),
    )
    widget = (
        request.param(ctx)
        if request.param is not base.AppRunInterface
        else request.param(ctx, 'test', 'run', '运行')
    )
    widget.on_interface_shown()
    widget.app_runner.start = Mock()
    widget.show_info_bar = Mock()
    yield widget, bus, keyboard_bus
    widget.on_interface_hidden()
    widget.close()


def deliver(bus: ContextEventBus, event: str, data: object = None) -> None:
    """真实工作线程调用已订阅回调，GUI事件由测试显式推进。"""
    callbacks = list(bus.callbacks.get(event, []))
    worker = Thread(
        target=lambda: [
            callback(ContextEventItem(event, data)) for callback in callbacks
        ]
    )
    worker.start()
    worker.join()


def test_external_events_are_queued_and_finished_releases_buttons(page) -> None:
    widget, bus, _ = page
    run = widget.ctx.run_context
    assert all(bus.has_event_listener(state) for state in State)
    gui_thread = get_ident()
    run.is_busy, run.is_context_stop, run.is_context_running = True, False, True
    run.run_status_text = '运行中'
    before = widget.state_text.text()
    deliver(bus, State.START)
    assert widget.state_text.text() == before
    # 日志回调应在 GUI 线程执行。
    widget.log_card.start.side_effect = lambda: (
        (_ for _ in ()).throw(AssertionError()) if get_ident() != gui_thread else None
    )
    QApplication.processEvents()
    assert '运行中' in widget.state_text.text()
    assert '暂停' in widget.start_btn.text()
    widget._on_start_clicked()
    run.switch_context_pause_and_run.assert_called_once()
    run.is_context_running, run.is_context_pause = False, True
    deliver(bus, State.PAUSE)
    QApplication.processEvents()
    assert '继续' in widget.start_btn.text()
    run.is_context_pause, run.is_context_stop = False, True
    deliver(bus, State.STOP)
    QApplication.processEvents()
    assert not widget.start_btn.isEnabled()
    assert widget.stop_btn.isEnabled()
    run.is_busy = False
    deliver(bus, State.FINISHED)
    QApplication.processEvents()
    assert widget.start_btn.isEnabled()
    assert not widget.stop_btn.isEnabled()


def test_busy_initialization_blocks_all_start_entries_and_stops(page) -> None:
    widget, _, _ = page
    widget.ctx.run_context.is_busy = True
    widget.on_context_state_changed()
    assert not widget.start_btn.isEnabled()
    assert widget.stop_btn.isEnabled()
    widget.run_app()
    if isinstance(widget, OneDragonPage):
        widget.run_app_by_item(SimpleNamespace(app_id='another'))
    widget.app_runner.start.assert_not_called()
    widget.show_info_bar.assert_called()
    widget._on_stop_clicked()
    widget.ctx.run_context.stop_running.assert_called_once()


def test_hidden_unsubscribes_and_pending_events_cannot_restart_logs(page) -> None:
    widget, bus, _ = page
    widget.ctx.run_context.is_busy = True
    widget.ctx.run_context.is_context_running = True
    widget.ctx.run_context.is_context_stop = False
    deliver(bus, State.START)
    widget.on_interface_hidden()
    QApplication.processEvents()
    assert not any(bus.has_event_listener(state) for state in State)
    widget.log_card.start.assert_not_called()
    widget.log_card.stop.assert_called()
    widget.on_interface_shown()
    assert '暂停' in widget.start_btn.text()
    assert all(len(bus.callbacks[state]) == 1 for state in State)


def test_keyboard_busy_feedback_is_on_gui_thread(page) -> None:
    widget, _, keyboard = page
    widget.ctx.run_context.is_busy = True
    deliver(keyboard, ContextKeyboardEventEnum.PRESS.value, 'f9')
    widget.show_info_bar.assert_not_called()
    QApplication.processEvents()
    widget.show_info_bar.assert_called_once()
    widget.app_runner.start.assert_not_called()


def test_one_dragon_signal_connected_once_after_reentry(page) -> None:
    widget, _, _ = page
    if not isinstance(widget, OneDragonPage):
        return
    for _ in range(3):
        widget.on_interface_hidden()
        widget.on_interface_shown()
    widget.run_all_apps_signal.emit()
    assert widget.app_runner.start.call_count == 1


def test_visible_busy_refresh_covers_claim_before_start_event(page) -> None:
    widget, _, _ = page
    widget.ctx.run_context.is_busy = True
    widget._busy_timer.timeout.emit()
    assert not widget.start_btn.isEnabled()
    assert widget.stop_btn.isEnabled()
    # 初始化取得运行权时尚无 START 事件，显示时也应采用真实 busy。
    widget.on_interface_hidden()
    widget.on_interface_shown()
    assert not widget.start_btn.isEnabled()
    assert widget.stop_btn.isEnabled()


def test_application_cards_update_only_on_gui_thread(page) -> None:
    widget, _, bus = page
    if not isinstance(widget, OneDragonPage):
        return
    refresh = widget.app_run_list.update_cards_display
    refresh.reset_mock()
    deliver(bus, ApplicationEventId.APPLICATION_START.value)
    refresh.assert_not_called()
    QApplication.processEvents()
    refresh.assert_called_once()
    refresh.reset_mock()
    deliver(bus, ApplicationEventId.APPLICATION_STOP.value)
    widget.on_interface_hidden()
    QApplication.processEvents()
    refresh.assert_not_called()


def test_repeated_busy_poll_does_not_clear_active_logs(page) -> None:
    widget, _, _ = page
    widget.ctx.run_context.is_context_running = True
    widget.ctx.run_context.is_context_stop = False
    widget.ctx.run_context.is_busy = True
    for _ in range(3):
        widget.on_context_state_changed()
    widget.log_card.start.assert_called_once()
