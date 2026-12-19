"""任务页使用真实入口协议的离线 Qt 测试。"""

import os
from concurrent.futures import Future
from datetime import datetime
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication, QBoxLayout, QWidget

from one_dragon.base.operation.application.application_const import DEFAULT_GROUP_ID
from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunResult,
    RunFinishReason,
)
from one_dragon.base.operation.application_run_record import AppRunRecordPeriod
from one_dragon.base.operation.operation_base import OperationResult
from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.gui.view.tasks.remielle_tasks_interface import RemielleTasksInterface


def test_inline_settings_keep_task_list_and_release_old_page(page):
    content = BaseInterface('inline_setting', '设置', '', page)
    content.on_interface_shown = Mock()
    content.on_interface_hidden = Mock()
    page.show_setting_content('每日设置', content)
    assert page.settings_content is content
    assert page.task_list.parent() is page.sidebar
    page.clear_setting_content()
    content.on_interface_hidden.assert_not_called()
    assert content.parent() is None
    assert page.settings_content is None


def test_medium_width_stacks_detail_without_losing_selection_or_settings(page, app):
    page.window().show()
    page.resize(690, 668)
    page.show()
    page.select_task('weekly')
    content = QWidget()
    page.show_setting_content('每周设置', content)
    app.processEvents()
    assert page.content_layout.direction() == QBoxLayout.Direction.TopToBottom
    assert page.detail.width() >= 600
    assert page.search.geometry().right() < page.category.geometry().left()
    page.resize(1030, 800)
    app.processEvents()
    assert page.content_layout.direction() == QBoxLayout.Direction.LeftToRight
    assert page._selected_id == 'weekly'
    assert page.settings_content is content


def test_settings_registered_after_initial_display_load_without_reselecting(page):
    window = page.window()
    window.show()
    page.show()
    manager = window.app_setting_manager
    manager.settable_app_ids = set()
    manager.show_inline_setting = Mock(return_value=False)
    page.refresh_status()
    manager.settable_app_ids = {'daily'}
    content = QWidget()

    def load(*args):
        page.show_setting_content('每日设置', content)
        return True

    manager.show_inline_setting.side_effect = load
    page.refresh_status()
    assert page.settings_content is content


def test_failed_inline_setting_waits_for_manual_retry_and_recovers(page):
    window = page.window()
    manager = window.app_setting_manager
    manager.show_inline_setting = Mock(side_effect=ValueError('损坏的设置'))
    window.show()
    page.show()
    for _ in range(4):
        page.refresh_status()
    assert manager.show_inline_setting.call_count == 1
    assert '失败' in page.setting_hint.text()
    assert page.setting_button.text() == '重试设置'
    assert page.setting_button.isVisible()
    content = QWidget()
    manager.show_app_setting.side_effect = lambda **kwargs: page.show_setting_content('每日设置', content)
    page.setting_button.click()
    page.refresh_status()
    assert page.settings_content is content
    assert page.setting_hint.isHidden()
    assert manager.show_inline_setting.call_count == 1


def test_partial_setting_failure_detaches_content_and_account_switch_can_reload(page):
    window = page.window()
    manager = window.app_setting_manager
    broken = BaseInterface('broken_setting', '损坏设置', '', page)
    broken.on_interface_shown = Mock(side_effect=ValueError('加载失败'))
    broken.on_interface_hidden = Mock()

    def load(*args):
        page.show_setting_content('设置', broken)
        return True

    manager.show_inline_setting = Mock(side_effect=load)
    window.show()
    page.show()
    assert page.settings_content is None
    assert broken.parent() is None
    assert broken.isHidden()
    assert page.setting_button.isVisible()
    broken.on_interface_shown.side_effect = None
    page.ctx.current_instance_idx = 2
    page.refresh_status()
    assert manager.show_inline_setting.call_count == 2
    assert page.settings_content is broken


def test_repeated_visibility_notifications_do_not_reload_inline_settings(page):
    content = BaseInterface('inline_setting', '设置', '', page)
    content.on_interface_shown = Mock()
    content.on_interface_hidden = Mock()
    page.show_setting_content('每日设置', content)
    page.on_interface_shown()
    page.on_interface_shown()
    assert content.on_interface_shown.call_count == 1
    page.on_interface_hidden()
    page.on_interface_hidden()
    assert content.on_interface_hidden.call_count == 1


def test_busy_disables_embedded_settings_and_account_change_detaches_them(page):
    content = BaseInterface('inline_setting', '设置', '', page)
    page.show_setting_content('每日设置', content)
    page.ctx.run_context.is_busy = True
    page.refresh_status()
    assert not content.isEnabled()
    page.ctx.current_instance_idx = 2
    page.refresh_status()
    assert page.settings_content is None


@pytest.fixture(scope='module')
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def page(app: QApplication):
    items = [
        SimpleNamespace(app_id='daily', app_name='每日任务', enabled=True),
        SimpleNamespace(app_id='weekly', app_name='每周任务', enabled=True),
        SimpleNamespace(app_id='off', app_name='停用任务', enabled=False),
    ]
    config = SimpleNamespace(app_list=items)

    def reorder(ids: list[str]) -> None:
        config.app_list = [
            next(item for item in items if item.app_id == key) for key in ids
        ]

    config.set_app_order = Mock(side_effect=reorder)
    records = {
        'daily': SimpleNamespace(
            record_period=AppRunRecordPeriod.DAILY, run_status_under_now=1
        ),
        'weekly': SimpleNamespace(
            record_period=AppRunRecordPeriod.WEEKLY, run_status_under_now=2
        ),
    }

    def enable(group: object, app_id: str, enabled: bool) -> None:
        next(item for item in items if item.app_id == app_id).enabled = enabled

    ctx = SimpleNamespace(
        ready_for_application=True,
        current_instance_idx=1,
        one_dragon_config=SimpleNamespace(
            current_active_instance=SimpleNamespace(name='测试账号')
        ),
        app_group_manager=SimpleNamespace(
            get_one_dragon_group_config=Mock(return_value=config),
            set_one_dragon_app_enable=Mock(side_effect=enable),
        ),
        run_context=SimpleNamespace(
            is_busy=False,
            stop_generation=0,
            get_run_record=lambda key, idx: records.get(key),
            submit_application=Mock(return_value=Future()),
        ),
    )
    window = QWidget()
    window.app_setting_manager = SimpleNamespace(
        settable_app_ids={'daily'}, show_app_setting=Mock()
    )
    widget = RemielleTasksInterface(ctx, window)
    widget.show_info_bar = Mock()
    yield widget
    widget.close()
    window.close()


def test_filter_period_disabled_and_empty(page: RemielleTasksInterface) -> None:
    assert page.objectName() == 'tasks_interface'
    assert '已完成' in page.status_label.text()
    page.category.setCurrentIndex(2)
    assert page.task_list.count() == 1
    assert page._selected_id == 'weekly'
    page.category.setCurrentIndex(3)
    assert page._selected_id == 'off'
    page.search.setText('不存在')
    assert page.task_list.count() == 0
    assert not page.run_button.isEnabled()
    assert page.empty_label.text() == '没有匹配的任务'


def test_compact_picker_and_filters_select_the_visible_task_without_enabling(page, app):
    page.window().show()
    page.resize(720, 700)
    page.show()
    app.processEvents()
    assert not page.compact_picker.isHidden() and page.task_list.isHidden()
    page.category.setCurrentText('已启用')
    assert page.compact_picker.count() == 2
    page.compact_picker.setCurrentIndex(1)
    assert page._selected_id == 'weekly'
    page.category.setCurrentText('运行失败')
    assert page.compact_picker.count() == 1 and page._selected_id == 'weekly'
    page.search.setText('找不到')
    assert page.compact_picker.isHidden() and not page.run_button.isEnabled()
    page.search.clear()
    page.resize(1050, 720)
    app.processEvents()
    assert page.compact_picker.isHidden() and not page.task_list.isHidden()
    assert page._selected_id == 'weekly'
    page.ctx.app_group_manager.set_one_dragon_app_enable.assert_not_called()
    page.ctx.run_context.submit_application.assert_not_called()


def test_missing_configuration_filter_and_actionable_reason(page):
    from one_dragon.base.operation.application.application_preparation import (
        ApplicationIssue,
    )
    page.ctx.run_context.get_application_issues = lambda app_id, *args: [ApplicationIssue('missing_plan', '尚未添加计划', app_id)] if app_id == 'weekly' else []
    page.refresh_status()
    page.category.setCurrentText('待配置')
    assert page.task_list.count() == 1
    assert page._selected_id == 'weekly'
    assert '待配置' in page.status_label.text()
    assert '尚未添加计划' in page.preparation_label.text()
    assert not page.run_button.isEnabled()


def test_simple_tasks_explain_no_extra_settings(page):
    page.select_task('weekly')
    assert '无需额外设置' in page.setting_hint.text()


def test_persisted_result_restored_for_selected_account(page):
    page.ctx.execution_history = SimpleNamespace(error='', snapshot=lambda: [{'tasks': [
        {'app_id': 'daily', 'instance_idx': 2, 'state': 'failed', 'status': '别的账号'},
        {'app_id': 'daily', 'instance_idx': 1, 'state': 'blocked', 'status': '尚未添加计划'},
    ]}])
    page.refresh_status()
    assert '尚未添加计划' in page.result_label.text()
    assert '别的账号' not in page.result_label.text()


def test_refresh_preserves_items_and_selection_while_updating_status(page):
    page.select_task('weekly')
    selected = page.task_list.currentItem()
    first = page.task_list.item(0)
    page.ctx.run_context.get_run_record('weekly', 1).run_status_under_now = 1
    page.refresh_status()
    assert page.task_list.currentItem() is selected
    assert page.task_list.item(0) is first
    assert page._selected_id == 'weekly'
    assert '已完成' in selected.text()
    assert '已完成' in page.status_label.text()
    changed = QSignalSpy(page.task_list.model().dataChanged)
    page.refresh_status()
    assert page.task_list.currentItem() is selected
    assert changed.count() == 0


def test_filtered_reorder_persists_entire_group(page: RemielleTasksInterface) -> None:
    page.category.setCurrentIndex(2)
    page._move_selected(-1)
    page.config.set_app_order.assert_called_once_with(['weekly', 'daily', 'off'])
    assert page._selected_id == 'weekly'


def test_completed_run_uses_existing_submission_without_reset(
    page: RemielleTasksInterface,
) -> None:
    page._run_selected()
    page.ctx.run_context.submit_application.assert_called_once_with(
        'daily', 1, DEFAULT_GROUP_ID
    )
    assert page._records['daily'].run_status_under_now == 1
    page.ctx.run_context.is_busy = True
    page._run_selected()
    assert page.ctx.run_context.submit_application.call_count == 1
    page.refresh_status()
    assert not page.run_button.isEnabled()
    assert not page.enable_switch.isEnabled()


def test_enable_settings_and_account_switch(page: RemielleTasksInterface) -> None:
    page._set_enabled(False)
    page.ctx.app_group_manager.set_one_dragon_app_enable.assert_called_once_with(
        page.config, 'daily', False
    )
    page._show_setting()
    page.window().app_setting_manager.show_app_setting.assert_called_once_with(
        app_id='daily',
        parent=page,
        group_id=DEFAULT_GROUP_ID,
        target=page.setting_button,
    )
    page.ctx.current_instance_idx = 2
    page._move_selected(1)
    page._run_selected()
    page.ctx.run_context.submit_application.assert_not_called()
    assert page.config.set_app_order.call_count == 0
    page.refresh_status()
    assert page._instance_idx == 2
    page.ctx.app_group_manager.get_one_dragon_group_config.assert_called_with(2)


def test_empty_missing_setting_and_submission_failure(
    page: RemielleTasksInterface,
) -> None:
    page.window().app_setting_manager.settable_app_ids.clear()
    page.refresh_status()
    assert not page.setting_button.isEnabled()
    page.ctx.run_context.submit_application.return_value = None
    page._run_selected()
    page.show_info_bar.assert_called_once()
    page.config.app_list = []
    page.refresh_status()
    assert page.empty_label.text() == '暂无任务'
    assert not page.run_button.isEnabled()


def test_visible_timer_and_narrow_layout(page: RemielleTasksInterface) -> None:
    page.window().resize(500, 750)
    page.window().show()
    page.resize(480, 700)
    page.show()
    QApplication.processEvents()
    assert page._timer.isActive()
    assert page.sidebar.width() < 480
    page.hide()
    assert not page._timer.isActive()


def test_record_error_and_no_active_account(page: RemielleTasksInterface) -> None:
    page.ctx.run_context.get_run_record = Mock(side_effect=ValueError('无效记录'))
    page.refresh_status()
    assert '读取失败' in page.status_label.text()
    page.ctx.one_dragon_config.current_active_instance = None
    page.refresh_status()
    assert page.account_label.text() == '未选择账号'
    assert not page.run_button.isEnabled()


def test_submit_error_is_visible_and_busy_blocks_changes(
    page: RemielleTasksInterface,
) -> None:
    page.ctx.run_context.submit_application.side_effect = RuntimeError('已停止')
    page._run_selected()
    page.show_info_bar.assert_called_once()
    page.ctx.run_context.is_busy = True
    page._set_enabled(False)
    page._move_selected(1)
    page.ctx.app_group_manager.set_one_dragon_app_enable.assert_not_called()
    page.config.set_app_order.assert_not_called()


@pytest.mark.parametrize(
    'reason, text',
    [
        (RunFinishReason.COMPLETED, '已完成'),
        (RunFinishReason.FAILED, '执行失败'),
        (RunFinishReason.NOT_STARTED, '初始化失败'),
        (RunFinishReason.STOPPED, '已停止'),
    ],
)
def test_background_result_is_queued_and_preserved(
    page: RemielleTasksInterface, reason: RunFinishReason, text: str
) -> None:
    page._run_selected()
    future = page.ctx.run_context.submit_application.return_value
    worker = Thread(
        target=lambda: future.set_result(
            ApplicationRunResult(reason, 'daily', 1, DEFAULT_GROUP_ID,
                                 operation_result=OperationResult(reason == RunFinishReason.COMPLETED))
        )
    )
    worker.start()
    worker.join()
    assert page.result_label.text() == ''
    QApplication.processEvents()
    assert text in page.result_label.text()
    assert '测试账号' in page.result_label.text()
    page.show_info_bar.assert_not_called()
    page.on_interface_shown()
    page.show_info_bar.assert_called_once()
    page.on_interface_shown()
    assert page.show_info_bar.call_count == 1


def test_empty_completed_result_is_not_a_success_notification(page):
    page._run_selected()
    page.ctx.run_context.submit_application.return_value.set_result(
        ApplicationRunResult(RunFinishReason.COMPLETED, 'daily', 1, DEFAULT_GROUP_ID))
    QApplication.processEvents()
    assert '失败' in page.result_label.text() and '已完成' not in page.result_label.text()


def test_future_exception_and_destroyed_page_are_safe(
    page: RemielleTasksInterface,
) -> None:
    page._run_selected()
    page.ctx.run_context.submit_application.return_value.set_exception(
        RuntimeError('初始化异常')
    )
    QApplication.processEvents()
    assert '初始化异常' in page.result_label.text()
    from shiboken6 import delete

    orphan = RemielleTasksInterface(page.ctx)
    future: Future[ApplicationRunResult] = Future()
    orphan._watch_future(future, '测试任务', 1)
    delete(orphan)
    future.set_result(
        ApplicationRunResult(RunFinishReason.NOT_STARTED, 'daily', 1, DEFAULT_GROUP_ID)
    )
    QApplication.processEvents()


def test_rows_refresh_real_status_enabled_and_metadata(
    page: RemielleTasksInterface,
) -> None:
    assert '已完成' in page.task_list.item(0).text()
    assert '已启用' in page.task_list.item(0).text()
    assert '2 / 3' in page.group_label.text()
    record = page._records['daily']
    record.run_status_under_now = 2
    record.run_time_float = 1796112000
    page.ctx.factory_manager = SimpleNamespace(
        plugin_infos=[
            SimpleNamespace(app_id='daily', description='来自插件清单的真实描述')
        ]
    )
    page._set_enabled(False)
    assert '失败' in page.task_list.item(0).text()
    assert '未启用' in page.task_list.item(0).text()
    assert '1 / 3' in page.group_label.text()
    assert page.description_label.text() == '来自插件清单的真实描述'
    assert '每日' in page.meta_label.text()
    assert '暂无记录' not in page.meta_label.text()


def test_not_ready_does_not_read_group_or_factory(page: RemielleTasksInterface) -> None:
    page.ctx.ready_for_application = False
    page.ctx.app_group_manager.get_one_dragon_group_config.reset_mock()
    page.ctx.run_context.get_run_record = Mock(
        side_effect=AssertionError('初始化前不应读取记录')
    )
    page.ctx.run_context.get_application_name = Mock(
        side_effect=AssertionError('初始化前不应读取工厂')
    )
    unready = RemielleTasksInterface(page.ctx)
    try:
        unready.refresh_status()
        unready._run_selected()
        assert not unready.run_button.isEnabled()
        assert '初始化' in unready.account_label.text()
        page.ctx.app_group_manager.get_one_dragon_group_config.assert_not_called()
        page.ctx.run_context.get_run_record.assert_not_called()
        page.ctx.run_context.get_application_name.assert_not_called()
    finally:
        unready.close()


def test_select_task_clears_filter_without_changing_configuration(
    page: RemielleTasksInterface,
) -> None:
    page.search.setText('不存在')
    page.category.setCurrentIndex(3)
    assert page.select_task('weekly')
    assert page._selected_id == 'weekly'
    assert page.search.text() == ''
    assert page.category.currentIndex() == 0
    assert not page.select_task('missing')
    page.config.set_app_order.assert_not_called()
    page.ctx.app_group_manager.set_one_dragon_app_enable.assert_not_called()


def test_fixed_configuration_keeps_open_editor_until_filter_changes(page):
    from one_dragon.base.operation.application.application_preparation import (
        ApplicationIssue,
    )
    checker = Mock(side_effect=lambda app_id, *args: [ApplicationIssue('missing_plan', '缺少计划', app_id)] if app_id == 'weekly' else [])
    page.ctx.run_context.get_application_issues = checker
    page.refresh_status()
    page.category.setCurrentText('待配置')
    content = QWidget()
    page.show_setting_content('每周设置', content)
    checker.side_effect = lambda *args: []
    page.refresh_status()
    assert page._selected_id == 'weekly'
    assert page.settings_content is content
    assert page.category.currentText() == '待配置'
    assert '待配置' not in page.status_label.text()
    page.search.setText('每日')
    assert page.task_list.count() == 0


def test_empty_search_restores_selection_and_editor(page):
    page.select_task('weekly')
    content = QWidget()
    page.show_setting_content('每周设置', content)
    page.search.setText('找不到的任务')
    assert page.task_list.count() == 0
    assert not page.run_button.isEnabled()
    page.search.clear()
    assert page._selected_id == 'weekly'
    assert page.settings_content is content


def test_completed_notice_does_not_erase_reason_on_refresh(page):
    page._run_selected()
    page.ctx.run_context.submit_application.return_value.set_result(
        ApplicationRunResult(RunFinishReason.NOT_STARTED, 'daily', 1, DEFAULT_GROUP_ID, status='初始化失败细节')
    )
    QApplication.processEvents()
    page._show_pending_result()
    page.refresh_status()
    assert '初始化失败细节' in page.result_label.text()


def test_late_result_cannot_fill_another_task_or_account(page):
    page._run_selected()
    future = page.ctx.run_context.submit_application.return_value
    page.select_task('weekly')
    future.set_result(ApplicationRunResult(RunFinishReason.FAILED, 'daily', 1, DEFAULT_GROUP_ID, status='每日任务失败'))
    QApplication.processEvents()
    assert '每日任务失败' not in page.result_label.text()
    page.ctx.current_instance_idx = 2
    page.refresh_status()
    assert '每日任务失败' not in page.result_label.text()
    page.show_info_bar.reset_mock()
    page._show_pending_result()
    page.show_info_bar.assert_not_called()


def test_auto_refresh_uses_shared_memory_history(page):
    page.ctx.execution_history = SimpleNamespace(
        cached_snapshot=Mock(return_value=[]), snapshot=Mock(side_effect=AssertionError('不能轮询磁盘')),
    )
    page.refresh_status()
    page.ctx.execution_history.cached_snapshot.assert_called_once()
    page.ctx.execution_history.snapshot.assert_not_called()


def test_newer_persisted_result_replaces_old_manual_feedback(page):
    page._run_selected()
    page.ctx.run_context.submit_application.return_value.set_result(
        ApplicationRunResult(RunFinishReason.FAILED, 'daily', 1, DEFAULT_GROUP_ID, status='旧失败')
    )
    QApplication.processEvents()
    page.ctx.execution_history = SimpleNamespace(cached_snapshot=lambda: [{'id': 'later', 'tasks': [{
        'app_id': 'daily', 'instance_idx': 1, 'state': 'succeeded', 'status': '新的真实成功',
        'updated_at': '2099-01-01T12:00:00',
    }]}])
    page.refresh_status()
    assert '新的真实成功' in page.result_label.text()
    assert '旧失败' not in page.result_label.text()


def test_hidden_filtered_setting_has_balanced_lifecycle(page):
    content = BaseInterface('setting', '设置', '', page)
    content.on_interface_shown = Mock()
    content.on_interface_hidden = Mock()
    page.show_setting_content('设置', content)
    page.on_interface_shown()
    assert content.on_interface_shown.call_count == 1
    page.search.setText('无结果')
    assert content.on_interface_hidden.call_count == 1
    page.on_interface_hidden()
    page.on_interface_shown()
    assert content.on_interface_shown.call_count == 1
    page.search.clear()
    assert content.on_interface_shown.call_count == 2
    assert page.settings_content is content


def test_fixed_external_configuration_keeps_task_without_editor(page):
    from one_dragon.base.operation.application.application_preparation import (
        ApplicationIssue,
    )
    checker = Mock(side_effect=lambda app_id, *args: [ApplicationIssue('missing_plan', '缺少路径', app_id)] if app_id == 'weekly' else [])
    page.ctx.run_context.get_application_issues = checker
    page.refresh_status()
    page.category.setCurrentText('待配置')
    page.on_interface_hidden()
    assert page.settings_content is None
    checker.side_effect = lambda *args: []
    page.on_interface_shown()
    assert page._selected_id == 'weekly'
    assert page.category.currentText() == '待配置'
    page.category.setCurrentText('全部')
    page.category.setCurrentText('待配置')
    page.refresh_status()
    assert page.task_list.count() == 0


def test_same_second_newer_report_replaces_feedback_without_reversing_order(page):
    from zzz_od.gui.view.tasks.remielle_tasks_interface import TaskFeedback
    older = {'id': 'older', 'tasks': [{
        'app_id': 'daily', 'instance_idx': 1, 'state': 'failed', 'status': '更早的旧报告',
        'updated_at': '2026-12-11T12:00:00',
    }]}
    current = {'id': 'current', 'tasks': []}
    page.ctx.execution_history = SimpleNamespace(cached_snapshot=lambda: [current, older])
    page._recent_feedback[(1, 'daily')] = TaskFeedback(1, 'daily', '新初始化失败',
        report_id='current', finished_at=datetime.fromisoformat('2026-12-11T12:00:00').timestamp() + 0.6)
    page.refresh_status()
    assert '新初始化失败' in page.result_label.text()
    newer = {'id': 'newer', 'tasks': [dict(older['tasks'][0], status='同一秒但更晚的实际结果')]}
    page.ctx.execution_history.cached_snapshot = lambda: [newer, current, older]
    page.refresh_status()
    assert '同一秒但更晚的实际结果' in page.result_label.text()
    assert '新初始化失败' not in page.result_label.text()
