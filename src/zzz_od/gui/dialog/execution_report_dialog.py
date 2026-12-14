"""本地运行报告及逐项处理，执行仍交给共享运行上下文。"""
from __future__ import annotations

import contextlib
import weakref
from concurrent.futures import Future
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    ComboBox,
    MessageBoxBase,
    PushButton,
    SubtitleLabel,
    TextEdit,
)

from one_dragon.base.operation.application.execution_history import ExecutionHistory
from one_dragon.utils.log_utils import log
from zzz_od.gui.services.execution_report_actions import (
    inspect_report_task,
    retry_report_task,
)
from zzz_od.gui.services.execution_report_presenter import build_report_view
from zzz_od.gui.widgets.remielle_theme import apply_control_skin

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_run_state import TaskOutcome
    from zzz_od.context.zzz_context import ZContext


class ExecutionReportDialog(MessageBoxBase):
    """关闭只退出报告，刷新及复制均不触发执行。"""

    configure_requested = Signal(object)
    retry_submitted = Signal(object, object)
    _retry_finished = Signal(object, object)

    def __init__(self, history: ExecutionHistory, parent: QWidget, *, ctx: ZContext | None = None) -> None:
        super().__init__(parent)
        self.history: ExecutionHistory = history
        self.ctx: ZContext | None = ctx
        self.reports: list[dict[str, Any]] = []
        self._tasks: list[dict[str, Any]] = []
        self._shown_id: str | None = None
        self._futures: dict[tuple, Future] = {}
        self._messages: dict[tuple, str] = {}
        self.viewLayout.addWidget(SubtitleLabel('运行报告', self))
        self.selector: ComboBox = ComboBox(self)
        header = QHBoxLayout()
        header.addWidget(self.selector, 1)
        self.refresh_button: PushButton = PushButton('刷新 / 重试保存', self)
        header.addWidget(self.refresh_button)
        self.viewLayout.addLayout(header)
        self.status_label: CaptionLabel = CaptionLabel(self)
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.viewLayout.addWidget(self.status_label)
        self.content: TextEdit = TextEdit(self)
        self.content.setReadOnly(True)
        self.content.setMinimumSize(min(600, max(320, parent.width() - 100)), min(360, max(160, parent.height() - 350)))
        self.viewLayout.addWidget(self.content, 1)
        self.task_selector: ComboBox = ComboBox(self)
        self.task_selector.setPlaceholderText('选择要处理的任务')
        self.viewLayout.addWidget(self.task_selector)
        actions = QHBoxLayout()
        self.configure_button: PushButton = PushButton('处理选中任务的配置', self)
        self.retry_button: PushButton = PushButton('重试选中任务', self)
        actions.addWidget(self.configure_button)
        actions.addWidget(self.retry_button)
        actions.addStretch(1)
        self.viewLayout.addLayout(actions)
        self.action_status: CaptionLabel = CaptionLabel(self)
        self.action_status.setWordWrap(True)
        self.action_status.setTextFormat(Qt.TextFormat.PlainText)
        self.viewLayout.addWidget(self.action_status)
        for widget in (self.task_selector, self.configure_button, self.retry_button, self.action_status):
            widget.setVisible(ctx is not None)
        self.selector.currentIndexChanged.connect(self._show_report)
        self.task_selector.currentIndexChanged.connect(self._highlight_task)
        self.task_selector.currentIndexChanged.connect(self._update_actions)
        self.retry_button.clicked.connect(self._retry_selected)
        self.configure_button.clicked.connect(self._configure_selected)
        self._retry_finished.connect(self._on_retry_finished, Qt.ConnectionType.QueuedConnection)
        self.yesButton.setText('复制报告')
        self.cancelButton.setText('关闭')
        self.yesButton.clicked.connect(lambda: QApplication.clipboard().setText(self.content.toPlainText()))
        self.refresh_button.clicked.connect(self._refresh_reports)
        apply_control_skin(self)
        self._refresh_reports()

    def _names(self) -> tuple[dict[str, str], dict[int, str]]:
        if self.ctx is None:
            return {}, {}
        accounts = {item.idx: item.name for item in self.ctx.one_dragon_config.instance_list
                    if item.name and not item.name.isdecimal()}
        miyoushe = getattr(getattr(self.parent(), 'chat_controller', None), 'miyoushe', None)
        if miyoushe is not None and any(item.idx == miyoushe.account for item in self.ctx.one_dragon_config.instance_list):
            nickname = (miyoushe.snapshot.get('selected_role') or {}).get('nickname')
            if nickname:
                accounts[miyoushe.account] = nickname
        ids = {entry['app_id'] for report in self.reports for entry in (report, *report['tasks'])}
        run = self.ctx.run_context
        names = {app_id: run.get_application_name(app_id) for app_id in ids if run.is_app_registered(app_id)}
        return names, accounts

    def _refresh_reports(self) -> None:
        """显式刷新才读取文件；保留原报告、任务及阅读位置。"""
        selected = self._shown_id
        self.refresh_button.setEnabled(False)
        blocked = self.selector.blockSignals(True)
        try:
            self.reports = self.history.snapshot()
            names, accounts = self._names()
            self.selector.clear()
            selected_index = 0
            for index, report in enumerate(self.reports):
                view = build_report_view(report, names, accounts)
                self.selector.addItem(f'{report["started_at"][:19].replace("T", " ")} · {accounts.get(report["instance_idx"], "未知账号")} · {view["title"]}')
                if report['id'] == selected:
                    selected_index = index
            self.selector.setCurrentIndex(selected_index if self.reports else -1)
            self._show_report(selected_index)
            if self.history.error:
                self.status_label.setText(f'{self.history.error}\n请检查磁盘空间、文件占用或修复文件后重试。路径：{self.history.path}')
                if not self.reports:
                    self.content.setPlainText(self.history.error)
            else:
                self.status_label.setText('已读取本地报告' if self.reports else '')
                if not self.reports:
                    self.content.setPlainText('暂无运行报告。后续执行结果会保存在本机，最多保留 30 轮。\n意外退出只记录中断，不自动续跑。')
        except Exception as error:
            log.exception('刷新运行报告失败')
            self.status_label.setText(f'报告暂不可用：{error}')
        finally:
            self.selector.blockSignals(blocked)
            self.refresh_button.setEnabled(True)

    def _show_report(self, index: int) -> None:
        if not 0 <= index < len(self.reports):
            self._tasks = []
            self.task_selector.clear()
            self._update_actions()
            return
        report = self.reports[index]
        same = self._shown_id == report['id']
        selected = self._task_key(self._selected_task()) if same else None
        self._shown_id = report['id']
        view = build_report_view(report, *self._names())
        if self.content.toPlainText() != view['lines']:
            scroll = self.content.verticalScrollBar().value() if same else 0
            cursor = self.content.textCursor()
            position, anchor = cursor.position(), cursor.anchor()
            self.content.setPlainText(view['lines'])
            if same:
                cursor = self.content.textCursor()
                cursor.setPosition(min(anchor, len(view['lines'])))
                cursor.setPosition(min(position, len(view['lines'])), QTextCursor.MoveMode.KeepAnchor)
                self.content.setTextCursor(cursor)
            self.content.verticalScrollBar().setValue(scroll)
        blocked = self.task_selector.blockSignals(True)
        self._tasks = view['tasks']
        self.task_selector.clear()
        row = 0
        for index, task in enumerate(self._tasks):
            self.task_selector.addItem(f'{task["name"]} · {task["account_name"]} · {task["state_label"]}')
            if self._task_key(task) == selected:
                row = index
        self.task_selector.setCurrentIndex(row if self._tasks else -1)
        self.task_selector.blockSignals(blocked)
        self._update_actions()

    def select_task(self, report_id: str, target: TaskOutcome) -> bool:
        """仅在轮次和任务均匹配时定位，不回退到最近一次或同名项目。"""
        key = report_id, target.instance_idx, target.app_id, target.group_id
        for index, report in enumerate(self.reports):
            if report['id'] != report_id:
                continue
            self.selector.setCurrentIndex(index)
            for row, task in enumerate(self._tasks):
                if self._task_key(task) == key:
                    if self.task_selector.currentIndex() == row:
                        self._highlight_task(row)
                    else:
                        self.task_selector.setCurrentIndex(row)
                    return self._task_key(self._selected_task()) == key
            break
        return False

    def _highlight_task(self, row: int) -> None:
        """手选和运行页定位共用同一选区，刷新列表时保持用户的阅读位置。"""
        if not 0 <= row < len(self._tasks):
            return
        block = self.content.document().findBlockByNumber(self._tasks[row]['title_block'])
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        self.content.setTextCursor(cursor)
        self.content.ensureCursorVisible()

    def _selected_task(self) -> dict[str, Any] | None:
        index = self.task_selector.currentIndex()
        return self._tasks[index] if 0 <= index < len(self._tasks) else None

    def _task_key(self, task: dict[str, Any] | None) -> tuple | None:
        return ((self._shown_id, task['instance_idx'], task['app_id'], task['group_id'])
                if task is not None else None)

    def _update_actions(self, _index: int = -1) -> None:
        task = self._selected_task()
        self.retry_button.setEnabled(False)
        self.configure_button.setEnabled(False)
        if self.ctx is None or task is None:
            self.action_status.setText('本轮没有可处理的逐项记录')
            return
        key = self._task_key(task)
        if key in self._futures and not self._futures[key].done():
            self.action_status.setText('重试已提交，等待运行结果')
            return
        result = inspect_report_task(self.ctx, task)
        self.retry_button.setEnabled(result.accepted)
        self.configure_button.setEnabled(bool(result.issues))
        previous = self._messages.get(key)
        self.action_status.setText(f'{previous}\n{result.message}' if previous and not result.accepted
                                   else previous or result.message)

    def _configure_selected(self) -> None:
        task = self._selected_task()
        if self.ctx is None or task is None:
            return
        result = inspect_report_task(self.ctx, task)
        self.action_status.setText(result.message)
        if result.issues:
            from zzz_od.gui.dialog.pre_flight_check_dialog import (
                PreFlightAction,
                PreFlightCheckDialog,
            )
            from zzz_od.gui.services.preparation_navigation import selected_issue_index
            issues = result.issues
            if len(issues) > 1:
                guard = self.ctx.run_context.stop_generation
                dialog = PreFlightCheckDialog([issue.message for issue in issues], self.parent())
                dialog.cancelButton.setText('返回报告')
                if dialog.exec() != PreFlightAction.CONFIGURE:
                    self._update_actions()
                    return
                if guard != self.ctx.run_context.stop_generation:
                    self._update_actions()
                    return
                index = selected_issue_index(dialog, len(issues))
                if index < 0:
                    self._update_actions()
                    return
            else:
                index = 0
            fresh = inspect_report_task(self.ctx, task)
            issue = issues[index]
            if issue not in fresh.issues:
                self._update_actions()
                return
            self.reject()
            self.configure_requested.emit(issue)

    def _retry_selected(self) -> None:
        task = self._selected_task()
        if self.ctx is None or task is None:
            return
        key = self._task_key(task)
        if key in self._futures and not self._futures[key].done():
            return
        result = retry_report_task(self.ctx, task)
        self.action_status.setText(result.message)
        if not result.accepted or result.future is None:
            self._update_actions()
            self.action_status.setText(result.message)
            return
        self._futures[key] = result.future
        self.retry_button.setEnabled(False)
        self.configure_button.setEnabled(False)
        self.retry_submitted.emit(result.future, task)
        dialog_ref = weakref.ref(self)

        def completed(future: Future) -> None:
            dialog = dialog_ref()
            if dialog is not None:
                with contextlib.suppress(RuntimeError):
                    dialog._retry_finished.emit(key, future)

        result.future.add_done_callback(completed)

    def _on_retry_finished(self, key: tuple, future: Future) -> None:
        if self._futures.get(key) is not future:
            return
        try:
            result = future.result()
            message = {'completed': '重试已完成', 'failed': '重试失败', 'partial': '重试部分完成',
                       'skipped': '重试已跳过', 'stopped': '重试已停止', 'not_started': '重试未启动'}.get(result.outcome, '结果未知')
            if result.status:
                message = f'{message} · {result.status}'
        except Exception as error:
            log.exception('报告任务重试失败')
            message = f'重试异常：{error}'
        self._messages[key] = message
        if self._task_key(self._selected_task()) == key:
            self._update_actions()
