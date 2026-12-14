"""报告操作只能作用于明确选中的任务，阅读与刷新不启动任务。"""
import os
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunResult,
    RunFinishReason,
)
from one_dragon.base.operation.application.execution_history import ExecutionHistory
from zzz_od.gui.dialog.execution_report_dialog import ExecutionReportDialog
from zzz_od.gui.services.execution_report_actions import ReportTaskAction


@pytest.fixture
def report_ui(tmp_path):
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    parent.resize(1100, 850)
    history = ExecutionHistory(tmp_path / 'runs.json')
    report = history.begin('one_dragon', 1, 'one_dragon')
    history.task(report, 'daily', 1, 'one_dragon', 'failed', '无法读取任务画面')
    history.task(report, 'weekly', 1, 'one_dragon', 'blocked', '缺少每周计划')
    history.finish(report, 'failed', '有任务未完成')
    ctx = SimpleNamespace(
        current_instance_idx=1,
        run_context=SimpleNamespace(
            is_app_registered=lambda app_id: True,
            get_application_name=lambda app_id: {'one_dragon': '日常流程', 'daily': '每日任务', 'weekly': '每周任务'}[app_id],
        ),
        one_dragon_config=SimpleNamespace(instance_list=[SimpleNamespace(idx=1, name='柚子控')]),
    )
    with patch('zzz_od.gui.dialog.execution_report_dialog.inspect_report_task', return_value=ReportTaskAction(True, '可以重试')):
        dialog = ExecutionReportDialog(history, parent, ctx=ctx)
        yield app, dialog, history, ctx
    parent.close()


def test_named_report_refresh_and_selection_never_execute(report_ui):
    app, dialog, history, ctx = report_ui
    with patch('zzz_od.gui.dialog.execution_report_dialog.retry_report_task') as retry:
        assert '柚子控' in dialog.content.toPlainText()
        assert '每日任务' in dialog.content.toPlainText()
        assert '无法读取任务画面' in dialog.content.toPlainText()
        dialog.task_selector.setCurrentIndex(1)
        dialog.refresh_button.click()
        assert dialog.task_selector.currentIndex() == 1
        retry.assert_not_called()


def test_retry_uses_selected_task_and_reports_real_terminal_state(report_ui):
    app, dialog, history, ctx = report_ui
    dialog.task_selector.setCurrentIndex(1)
    future = Future()
    with patch('zzz_od.gui.dialog.execution_report_dialog.retry_report_task', return_value=ReportTaskAction(True, '重试已提交', future)) as retry:
        dialog.retry_button.click()
        assert retry.call_args.args[1]['app_id'] == 'weekly'
        assert '已提交' in dialog.action_status.text()
        assert not dialog.retry_button.isEnabled()
        future.set_result(ApplicationRunResult(RunFinishReason.NOT_STARTED, 'weekly', 1, 'one_dragon', status='账号状态已变化'))
        app.processEvents()
        assert '账号状态已变化' in dialog.action_status.text()
        assert '已完成' not in dialog.action_status.text()


def test_configure_rechecks_and_emits_selected_issue(report_ui):
    from one_dragon.base.operation.application.application_preparation import (
        ApplicationIssue,
    )
    app, dialog, history, ctx = report_ui
    issue = ApplicationIssue('missing_plan', '缺少计划', 'weekly')
    received = []
    dialog.configure_requested.connect(received.append)
    with patch('zzz_od.gui.dialog.execution_report_dialog.inspect_report_task', return_value=ReportTaskAction(False, '请配置', issues=[issue])):
        dialog.task_selector.setCurrentIndex(1)
        dialog.configure_button.click()
    assert received == [issue]


def test_refresh_does_not_reset_same_report_reading_position(report_ui):
    app, dialog, history, ctx = report_ui
    dialog.show()
    app.processEvents()
    cursor = dialog.content.textCursor()
    cursor.setPosition(8)
    cursor.setPosition(15, cursor.MoveMode.KeepAnchor)
    dialog.content.setTextCursor(cursor)
    dialog.refresh_button.click()
    assert dialog.content.textCursor().selectionStart() == 8
    assert dialog.content.textCursor().selectionEnd() == 15


def test_old_retry_message_does_not_hide_current_rejection(report_ui):
    app, dialog, history, ctx = report_ui
    dialog._messages[dialog._task_key(dialog._selected_task())] = '上次重试失败'
    with patch('zzz_od.gui.dialog.execution_report_dialog.inspect_report_task', return_value=ReportTaskAction(False, '请先切换账号')):
        dialog._update_actions()
    assert '请先切换账号' in dialog.action_status.text()
    assert not dialog.retry_button.isEnabled()


def test_superseded_future_cannot_update_same_task(report_ui):
    app, dialog, history, ctx = report_ui
    key = dialog._task_key(dialog._selected_task())
    old, new = Future(), Future()
    old.set_result(ApplicationRunResult(RunFinishReason.FAILED, 'daily', 1, 'one_dragon', status='旧结果'))
    dialog._futures[key] = new
    dialog._on_retry_finished(key, old)
    assert key not in dialog._messages


def test_cancel_configure_updates_account_state(report_ui):
    from one_dragon.base.operation.application.application_preparation import (
        ApplicationIssue,
    )
    app, dialog, history, ctx = report_ui
    ctx.run_context.stop_generation = 0
    issues = [ApplicationIssue('missing_plan', '缺计划', 'daily'), ApplicationIssue('missing_team', '缺编队', 'daily')]
    with patch('zzz_od.gui.dialog.execution_report_dialog.inspect_report_task', side_effect=[
        ReportTaskAction(False, '缺配置', issues=issues), ReportTaskAction(False, '账号已切换'),
    ]), patch('zzz_od.gui.dialog.pre_flight_check_dialog.PreFlightCheckDialog', return_value=SimpleNamespace(
        cancelButton=Mock(), exec=lambda: 0,
    )):
        dialog._configure_selected()
    assert '账号已切换' in dialog.action_status.text()


def test_select_task_locates_exact_report_account_and_group_without_retry(report_ui):
    from one_dragon.base.operation.application.application_run_state import TaskOutcome
    _, dialog, history, _ = report_ui
    report = history.begin('one_dragon', 1, 'one_dragon')
    for idx, group in ((1, 'daily'), (2, 'weekly'), (1, 'weekly')):
        history.task(report, 'daily', idx, group, 'failed', '无法读取任务画面')
    history.finish(report, 'failed', '存在失败')
    history.begin('daily', 1, 'weekly')
    dialog.refresh_button.click()
    row = TaskOutcome('daily', 1, 'weekly', 'failed', '无法读取任务画面')
    with patch('zzz_od.gui.dialog.execution_report_dialog.retry_report_task') as retry:
        assert dialog.select_task(report, row)
        assert dialog._task_key(dialog._selected_task()) == (report, 1, 'daily', 'weekly')
        cursor = dialog.content.textCursor()
        assert '每日任务' in cursor.selectedText()
        assert cursor.blockNumber() == dialog.content.document().blockCount() - 3
        assert not dialog.select_task('expired', row)
        assert not dialog.select_task(report, TaskOutcome('daily', 3, 'weekly', 'failed', ''))
        retry.assert_not_called()


def test_changing_report_task_keeps_highlight_and_action_target_together(report_ui):
    _, dialog, _, _ = report_ui
    with patch('zzz_od.gui.dialog.execution_report_dialog.retry_report_task') as retry:
        dialog.task_selector.setCurrentIndex(1)
        assert dialog._selected_task()['app_id'] == 'weekly'
        assert '每周任务' in dialog.content.textCursor().selectedText()
        dialog.task_selector.setCurrentIndex(0)
        assert dialog._selected_task()['app_id'] == 'daily'
        assert '每日任务' in dialog.content.textCursor().selectedText()
        retry.assert_not_called()
