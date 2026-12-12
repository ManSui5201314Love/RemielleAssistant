import os
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QDate, QObject, Signal
from PySide6.QtWidgets import QApplication, QWidget

from one_dragon.base.config.schedule_config import ScheduleTask
from one_dragon.base.operation.application.schedule_service import ScheduleService
from zzz_od.gui.view.schedule.schedule_interface import (
    ScheduleEditor,
    ScheduleInterface,
)


class Controller(QObject):
    changed = Signal()
    error = Signal(str)

    def __init__(self):
        super().__init__()
        self.service = SimpleNamespace(tasks=[], pending_count=0, running_task_id=None,
                                       next_run=ScheduleService.next_run)
        self.error_message = ''
        for name in ('upsert', 'remove', 'set_enabled', 'run_now', 'cancel_pending',
                     'stop_all', 'toggle_pause', 'reload'):
            setattr(self, name, Mock(return_value=True))


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def setup(app):
    account = SimpleNamespace(idx=1, name='账号一')
    ctx = SimpleNamespace(one_dragon_config=SimpleNamespace(instance_list=[account],
                          current_active_instance=account), run_context=SimpleNamespace(
                          standalone_apps=['charge'], is_app_standalone_available=lambda _: True,
                          get_application_name=lambda _: '电量计划', run_status_text='已停止',
                          is_context_pause=False, is_context_running=False, is_busy=False))
    parent = QWidget()
    parent.resize(1000, 820)
    controller = Controller()
    yield ctx, controller, parent
    parent.close()


def task():
    return ScheduleTask('old', '晚间任务', 1, 'one_dragon', last_trigger_at='2026-01-01T04:00:00',
                        last_status='success', last_message='完成')


def test_unchanged_refresh_preserves_card_and_updates_running_state(setup):
    ctx, controller, parent = setup
    controller.service.tasks = [task()]
    page = ScheduleInterface(ctx, controller, parent)
    card = page.cards[0]
    page.refresh()
    assert page.cards[0] is card
    controller.service.running_task_id = task().id
    page.refresh()
    assert page.cards[0] is card
    assert not card.buttons['立即运行'].isEnabled()
    controller.service.tasks = [replace(task(), last_status='failed', last_message='测试失败')]
    page.refresh()
    assert page.cards[0] is card
    assert '测试失败' in page.cards[0].status_label.text()
    ctx.one_dragon_config.instance_list[0].name = '新的账号名'
    page.refresh()
    assert '新的账号名' in page.cards[0].summary_label.text()


def test_editor_edit_preserves_identity_and_history_copy_clears_history(setup):
    ctx, controller, parent = setup
    original = task()
    controller.service.tasks = [original]
    editor = ScheduleEditor(ctx, controller, original, parent=parent)
    editor.name_edit.setText('改名')
    edited = editor.build_task()
    assert edited.id == original.id
    assert edited.last_trigger_at == original.last_trigger_at
    assert edited.last_status == 'success'
    copy = ScheduleEditor(ctx, controller, original, duplicate=True, parent=parent).build_task()
    assert copy.id != original.id
    assert copy.name.endswith('（副本）')
    assert copy.last_trigger_at == copy.last_status == copy.last_message == ''
    controller.service.tasks = [replace(original, last_trigger_at='2026-12-01T04:00:00', last_status='running')]
    assert editor.build_task().last_trigger_at == '2026-12-01T04:00:00'
    controller.service.tasks.clear()
    assert not editor.validate()
    assert '删除' in editor.error_label.text()


def test_editor_weekly_once_and_missing_account_validation(setup):
    ctx, controller, parent = setup
    controller.service.tasks = [task()]
    editor = ScheduleEditor(ctx, controller, task(), parent=parent)
    editor.repeat_combo.setCurrentIndex(editor.repeat_combo.findData('weekly'))
    for checkbox in editor.week_checks:
        checkbox.setChecked(False)
    assert not editor.validate()
    assert '星期' in editor.error_label.text()
    editor.week_checks[2].setChecked(True)
    assert editor.build_task().weekdays == [3]
    editor.repeat_combo.setCurrentIndex(editor.repeat_combo.findData('once'))
    editor.date_edit.setDate(QDate.currentDate().addDays(-1))
    assert not editor.validate()
    assert '未来时间' in editor.error_label.text()
    editor.enabled_check.setChecked(False)
    assert editor.build_task().repeat == 'once'
    ctx.one_dragon_config.instance_list.clear()
    assert not editor.validate()
    assert '账号' in editor.error_label.text()
    controller.upsert.assert_not_called()


def test_save_failure_keeps_inputs_and_valid_save_uses_real_target(setup):
    ctx, controller, parent = setup
    editor = ScheduleEditor(ctx, controller, parent=parent)
    editor.name_edit.setText('电量补给')
    editor.target_combo.setCurrentIndex(editor.target_combo.findData('charge'))
    controller.upsert.return_value = False
    controller.error_message = '磁盘只读'
    assert not editor.validate()
    assert editor.name_edit.text() == '电量补给'
    assert editor.error_label.text() == '磁盘只读'
    controller.upsert.return_value = True
    assert editor.validate()
    assert editor.saved_task.app_id == 'charge'
    assert editor.saved_task.instance_idx == 1


def test_target_removed_during_edit_cannot_save(setup):
    ctx, controller, parent = setup
    editor = ScheduleEditor(ctx, controller, parent=parent)
    editor.name_edit.setText('任务')
    editor.target_combo.setCurrentIndex(editor.target_combo.findData('charge'))
    ctx.run_context.standalone_apps.clear()
    assert not editor.validate()
    assert '目标' in editor.error_label.text()


def test_page_real_controls_status_and_empty_state(setup):
    ctx, controller, parent = setup
    page = ScheduleInterface(ctx, controller, parent)
    assert not page.empty_label.isHidden()
    controller.service.tasks = [replace(task(), last_status='queued', last_message='等待当前任务结束')]
    controller.service.pending_count = 1
    controller.changed.emit()
    assert page.empty_label.isHidden()
    assert '等待当前任务结束' in page.cards[0].status_label.text()
    assert not page.cards[0].buttons['立即运行'].isEnabled()
    page.cards[0].buttons['取消排队'].click()
    controller.cancel_pending.assert_called_with('old')
    page.cancel_button.click()
    controller.cancel_pending.assert_called_with()
    ctx.run_context.is_context_pause = True
    page.refresh()
    assert page.pause_button.text() == '继续'
    page.pause_button.click()
    controller.toggle_pause.assert_called_once_with()
    page.stop_button.click()
    controller.stop_all.assert_called_once_with()


def test_reload_error_recovery_and_timer_lifecycle(setup, app):
    ctx, controller, parent = setup
    page = ScheduleInterface(ctx, controller, parent)
    controller.error.emit('配置读取失败')
    assert page.error_label.text() == '配置读取失败'
    page.reload_button.click()
    controller.reload.assert_called_once_with()
    assert page.error_label.isHidden()
    page.resize(420, 600)
    page.show()
    page.on_interface_shown()
    app.processEvents()
    assert page.timer.isActive()
    page.hide()
    assert not page.timer.isActive()


def test_card_actions_use_current_plan_and_delete_requires_confirmation(setup, monkeypatch):
    ctx, controller, parent = setup
    controller.service.tasks = [task()]
    page = ScheduleInterface(ctx, controller, parent)
    page.cards[0].buttons['立即运行'].click()
    controller.run_now.assert_called_once_with('old')
    page.open_editor = Mock()
    latest = replace(task(), name='刚更新的计划', time='18:30')
    controller.service.tasks = [latest]
    page.refresh()
    page.cards[0].copy_action.trigger()
    page.open_editor.assert_called_once_with(controller.service.tasks[0], duplicate=True)
    dialog = Mock()
    dialog.exec.return_value = False
    monkeypatch.setattr('zzz_od.gui.view.schedule.schedule_interface.MessageBox', Mock(return_value=dialog))
    page.confirm_delete(task())
    controller.remove.assert_not_called()
    dialog.exec.return_value = True
    page.confirm_delete(task())
    controller.remove.assert_called_once_with('old')


def test_filter_next_plan_sort_by_time_and_plain_names_do_not_edit_tasks(setup):
    from datetime import datetime
    ctx, controller, parent = setup
    controller.service.tasks = [
        replace(task(), time='21:00', name='<b>晚间</b>'),
        replace(task(), time='06:15', id='early', instance_idx=2, name='补给', last_status='partial'),
        replace(task(), id='off', enabled=False, name='休息'),
    ]
    controller.service.next_run = lambda item, now: datetime.fromisoformat('2030-01-01T' + item.time) if item.enabled else None
    page = ScheduleInterface(ctx, controller, parent)
    first, early, off = page.cards
    from PySide6.QtCore import Qt
    assert first.name_label.textFormat() == Qt.TextFormat.PlainText
    assert '补给' in page.upcoming.text()
    page.by_time.click()
    assert [page.cards_layout.itemAt(i).widget() for i in range(3)] == [early, first, off]
    page.category.setCurrentText('当前账号')
    assert early.isHidden() and '晚间' in page.upcoming.text()
    page.category.setCurrentText('需要处理')
    assert not early.isHidden() and '部分完成' in early.status_label.text()
    page.search.setText('21:00')
    assert page.upcoming.isHidden()
    page.empty_action.click()
    assert not first.isHidden() and not off.isHidden()
    page.by_time.click()
    assert page.cards_layout.itemAt(0).widget() is first
    controller.upsert.assert_not_called()
    controller.run_now.assert_not_called()


def test_search_and_enabled_filter_keep_cards_and_allow_reset(setup):
    ctx, controller, parent = setup
    controller.service.tasks = [task(), replace(task(), id='second', name='周末补给',
                                               app_id='charge', enabled=False)]
    page = ScheduleInterface(ctx, controller, parent)
    first, second = page.cards
    page.search.setText('电量')
    assert first.isHidden()
    assert not second.isHidden()
    page.category.setCurrentIndex(1)
    assert all(card.isHidden() for card in page.cards)
    assert '没有匹配' in page.empty_label.text()
    page.empty_action.click()
    assert not page.search.text()
    assert page.category.currentIndex() == 0
    assert not first.isHidden() and not second.isHidden()
    assert page.cards == [first, second]
    page.search.setText('账号一')
    assert not first.isHidden() and not second.isHidden()
    page.category.setCurrentIndex(2)
    assert first.isHidden() and not second.isHidden()
    controller.service.tasks[1] = replace(controller.service.tasks[1], enabled=True)
    page.refresh()
    assert second.isHidden()
    assert page.empty_action.text() == '清除筛选'


def test_reorder_and_remove_preserve_remaining_card_and_latest_callbacks(setup):
    ctx, controller, parent = setup
    controller.service.tasks = [task(), replace(task(), id='second', name='补给')]
    page = ScheduleInterface(ctx, controller, parent)
    first, second = page.cards
    latest = replace(task(), name='新名称', time='20:40', enabled=False)
    controller.service.tasks = [controller.service.tasks[1], latest]
    page.refresh()
    assert page.cards == [second, first]
    assert page.cards_layout.itemAt(0).widget() is second
    assert not first.enabled_check.isChecked()
    assert first.time_label.text() == '20:40'
    page.open_editor = Mock()
    first.buttons['编辑'].click()
    page.open_editor.assert_called_once_with(latest)
    controller.service.tasks = [latest]
    page.refresh()
    assert page.cards == [first]
    assert second.isHidden()
