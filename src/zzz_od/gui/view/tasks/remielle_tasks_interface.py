"""现有蕾米埃尔小助手任务组的浏览、排序与单项运行入口。"""

from __future__ import annotations

import contextlib
import time
import weakref
from concurrent.futures import CancelledError, Future
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QHideEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QHBoxLayout,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    FluentIcon,
    ListWidget,
    PrimaryPushButton,
    PushButton,
    SearchLineEdit,
    SubtitleLabel,
    SwitchButton,
    ToolButton,
    TransparentTogglePushButton,
)

from one_dragon.base.operation.application.application_const import DEFAULT_GROUP_ID
from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_context import (
    ApplicationRunResult,
)
from one_dragon.base.operation.application_run_record import (
    AppRunRecord,
    AppRunRecordPeriod,
)
from one_dragon.utils.log_utils import log
from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.application.task_preparation import TaskPreparation
from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    RemielleIconBadge,
    apply_control_skin,
    apply_primary_skin,
    apply_settings_skin,
)
from zzz_od.gui.widgets.task_list_delegate import ROW_DETAIL, TaskListDelegate

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_group_config import (
        ApplicationGroupConfig,
        ApplicationGroupConfigItem,
    )
    from zzz_od.context.zzz_context import ZContext


@dataclass(frozen=True, slots=True)
class TaskFeedback:
    """一次结果始终属于提交时的账号和任务，与通知是否已显示无关。"""

    instance_idx: int
    app_id: str
    message: str
    run_id: str | None = None
    report_id: str | None = None
    finished_at: float = field(default_factory=time.time)


class RemielleTasksInterface(BaseInterface):
    """读取真实配置和记录，所有执行均交给现有运行上下文。"""

    _run_completed = Signal(object)

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        super().__init__('tasks_interface', '任务', FluentIcon.CALENDAR, parent)
        self.ctx: ZContext = ctx
        self.config: ApplicationGroupConfig | None = None
        self._instance_idx: int | None = None
        self._selected_id: str | None = None
        self._preferred_id: str | None = None
        self._records: dict[str, AppRunRecord | None] = {}
        self._record_errors: set[str] = set()
        self._issues: dict[str, list[ApplicationIssue]] = {}
        self._latest_results: dict[str, dict] = {}
        self._report_order: dict[str, int] = {}
        self._pending_results: dict[int, TaskFeedback] = {}
        self._recent_feedback: dict[tuple[int, str], TaskFeedback] = {}
        self._page_active: bool = False
        self.settings_content: QWidget | None = None
        self._settings_key: tuple[int, str] | None = None
        self._settings_error_key: tuple[int, str] | None = None
        self._settings_active: bool = False
        self._run_completed.connect(
            self._on_run_completed, Qt.ConnectionType.QueuedConnection
        )
        self._timer: QTimer = QTimer(self)
        self._timer.setInterval(750)
        self._timer.timeout.connect(self.refresh_status)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 20, 28, 24)
        root.setSpacing(18)
        page_heading = RemiellePageHeader('任务', self)
        self.account_label: BodyLabel = BodyLabel('', self)
        self.account_label.setTextFormat(Qt.TextFormat.PlainText)
        page_heading.add_action(self.account_label)
        self.report_button: PushButton = PushButton(FluentIcon.HISTORY, '运行报告', self)
        self.report_button.clicked.connect(self._show_report)
        page_heading.add_action(self.report_button)
        root.addWidget(page_heading)
        self.content_layout: QBoxLayout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.content_layout.setSpacing(16)
        root.addLayout(self.content_layout, 1)

        self.sidebar: QWidget = QWidget(self)
        self.sidebar.setFixedWidth(236)
        left = QVBoxLayout(self.sidebar)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(10)
        self.search: SearchLineEdit = SearchLineEdit(self.sidebar)
        self.search.setPlaceholderText('搜索任务')
        self.category: ComboBox = ComboBox(self.sidebar)
        self.category.addItems(['全部', '每日', '每周', '未启用', '待配置', '已启用', '运行失败'])
        self.category.setAccessibleName('筛选任务')
        self.group_label: CaptionLabel = CaptionLabel('', self.sidebar)
        self.task_list: ListWidget = ListWidget(self.sidebar)
        self.task_list.setItemDelegate(TaskListDelegate(self.task_list))
        self.task_list.setAccessibleName('任务列表')
        self.compact_picker = ComboBox(self.sidebar)
        self.compact_picker.setAccessibleName('选择任务')
        self.compact_picker.setPlaceholderText('选择任务')
        self.compact_picker.hide()
        self._narrow: bool = False
        self.task_list.setSpacing(2)
        self.empty_label: BodyLabel = BodyLabel('', self.sidebar)
        self.empty_label.setWordWrap(True)
        self.filter_layout: QBoxLayout = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.filter_layout.addWidget(self.search, 2)
        self.filter_layout.addWidget(self.category, 1)
        left.addLayout(self.filter_layout)
        left.addWidget(self.group_label)
        left.addWidget(self.compact_picker)
        left.addWidget(self.task_list, 1)
        left.addWidget(self.empty_label)
        self.content_layout.addWidget(self.sidebar)

        self.detail: QWidget = QWidget(self)
        self.detail.setMinimumWidth(0)
        right = QVBoxLayout(self.detail)
        right.setContentsMargins(12, 0, 4, 8)
        right.setSpacing(10)
        self.task_title: SubtitleLabel = SubtitleLabel('请选择任务', self.detail)
        self.task_title.setWordWrap(True)
        self.status_label: BodyLabel = BodyLabel('', self.detail)
        self.status_label.setWordWrap(True)
        self.description_label: CaptionLabel = CaptionLabel('', self.detail)
        self.description_label.setWordWrap(True)
        self.meta_label: CaptionLabel = CaptionLabel('', self.detail)
        self.meta_label.setWordWrap(True)
        self.enable_switch: SwitchButton = SwitchButton('启用', self.detail)
        self.enable_switch.setOnText('已启用')
        self.enable_switch.setOffText('未启用')
        self.run_button: PrimaryPushButton = PrimaryPushButton(
            '运行此任务', self.detail
        )
        apply_primary_skin(self.run_button)
        self.setting_button: PushButton = PushButton('设置', self.detail)
        self.setting_hint: BodyLabel = BodyLabel('', self.detail)
        self.setting_hint.setWordWrap(True)
        self.up_button: ToolButton = ToolButton(FluentIcon.UP, self.detail)
        self.down_button: ToolButton = ToolButton(FluentIcon.DOWN, self.detail)
        self.up_button.setToolTip('任务上移')
        self.down_button.setToolTip('任务下移')
        self.up_button.setAccessibleName('任务上移')
        self.down_button.setAccessibleName('任务下移')
        heading = QHBoxLayout()
        self.task_icon = RemielleIconBadge(FluentIcon.CALENDAR, self.detail)
        self.show_steps = TransparentTogglePushButton(FluentIcon.INFO, '流程', self.detail)
        self.show_steps.setToolTip('查看任务说明与执行步骤')
        self.show_steps.toggled.connect(self.description_label.setVisible)
        heading.addWidget(self.task_icon)
        heading.addWidget(self.task_title, 1)
        heading.addWidget(self.show_steps)
        heading.addWidget(self.up_button)
        heading.addWidget(self.down_button)
        right.addLayout(heading)
        state_row = QHBoxLayout()
        state_row.addWidget(self.status_label)
        state_row.addSpacing(12)
        state_row.addWidget(self.meta_label, 1)
        right.addLayout(state_row)
        right.addWidget(self.description_label)
        missing = QHBoxLayout()
        missing.setSpacing(14)
        self.preparation_label: CaptionLabel = CaptionLabel('', self.detail)
        self.preparation_label.setWordWrap(True)
        missing.addWidget(self.preparation_label, 1)
        self.prepare_button: PushButton = PushButton(FluentIcon.EDIT, '处理缺项', self.detail)
        self.prepare_button.clicked.connect(self._resolve_issue)
        missing.addWidget(self.prepare_button)
        right.addLayout(missing)
        self.result_label: BodyLabel = BodyLabel('', self.detail)
        self.result_label.setWordWrap(True)
        right.addWidget(self.result_label)
        self.action_layout: QBoxLayout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.action_layout.addWidget(self.enable_switch)
        self.action_layout.addStretch(1)
        self.action_layout.addWidget(self.run_button)
        self.action_layout.addWidget(self.setting_button)
        right.addLayout(self.action_layout)
        right.addWidget(self.setting_hint)
        self.settings_host: QWidget = QWidget(self.detail)
        self.settings_layout: QVBoxLayout = QVBoxLayout(self.settings_host)
        self.settings_layout.setContentsMargins(0, 8, 0, 0)
        right.addWidget(self.settings_host, 1)
        self.content_layout.addWidget(self.detail, 1)
        self.search.textChanged.connect(self._filter_tasks)
        self.category.currentIndexChanged.connect(self._filter_tasks)
        self.task_list.currentItemChanged.connect(self._selection_changed)
        self.compact_picker.currentIndexChanged.connect(self.task_list.setCurrentRow)
        self.enable_switch.checkedChanged.connect(self._set_enabled)
        self.run_button.clicked.connect(self._run_selected)
        self.setting_button.clicked.connect(self._show_setting)
        self.up_button.clicked.connect(lambda: self._move_selected(-1))
        self.down_button.clicked.connect(lambda: self._move_selected(1))
        self.refresh_status()
        apply_control_skin(self)
        for label in (self.task_title, self.status_label, self.description_label, self.meta_label,
                      self.result_label, self.preparation_label, self.setting_hint):
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.preparation_label.setTextColor(LIGHT_PALETTE.gold, DARK_PALETTE.gold)

    def _error(self, message: str) -> None:
        """记录失败并给出可见反馈。"""
        log.exception(message)
        self.show_info_bar('任务操作失败', message)

    def _show_report(self) -> None:
        from zzz_od.gui.dialog.execution_report_dialog import ExecutionReportDialog
        history = getattr(self.ctx, 'execution_history', None)
        if history is not None:
            dialog = ExecutionReportDialog(history, self.window(), ctx=self.ctx)
            dialog.configure_requested.connect(self._open_issue)
            dialog.retry_submitted.connect(lambda future, task: self._watch_future(
                future, task['name'], task['instance_idx'], task['app_id']))
            dialog.exec()
            self.refresh_status()

    def _resolve_issue(self) -> None:
        from zzz_od.gui.dialog.pre_flight_check_dialog import (
            PreFlightAction,
            PreFlightCheckDialog,
        )
        from zzz_od.gui.services.preparation_navigation import selected_issue_index

        app = self._selected_app()
        issues = self._issues.get(app.app_id, []) if app else []
        if not issues or self.ctx.run_context.is_busy:
            return
        instance_idx = self._instance_idx
        generation = self.ctx.run_context.stop_generation
        dialog = PreFlightCheckDialog([issue.message for issue in issues], self.window())
        dialog.cancelButton.setText('关闭')
        if dialog.exec() != PreFlightAction.CONFIGURE:
            return
        index = selected_issue_index(dialog, len(issues))
        if (index < 0 or instance_idx != self.ctx.current_instance_idx
                or generation != self.ctx.run_context.stop_generation or self.ctx.run_context.is_busy):
            self.show_info_bar('操作已取消', '账号或运行状态已改变，请重新检查缺项。')
            return
        self._open_issue(issues[index])

    def _open_issue(self, issue: ApplicationIssue) -> None:
        from zzz_od.gui.services.preparation_navigation import open_preparation_issue

        if issue.main_route == 'tasks_interface' and issue.app_id == self._selected_id:
            self._show_setting()
        elif not open_preparation_issue(self, self.ctx, issue):
            self.show_info_bar('配置页暂不可用', '请在任务或资源管理中处理此缺项。')

    def refresh_status(self) -> None:
        """在界面线程刷新账号、配置和当前周期的状态，不修改运行记录。"""
        try:
            if not self.ctx.ready_for_application:
                self.config = None
                self._records.clear()
                self._record_errors.clear()
                self._filter_tasks()
                self.account_label.setText('正在初始化任务，请稍候')
                self.empty_label.setText('初始化完成后显示任务')
                return
            idx = self.ctx.current_instance_idx
            if idx != self._instance_idx:
                self.clear_setting_content()
                self._selected_id = None
                self._preferred_id = None
                self._instance_idx = idx
            instance = self.ctx.one_dragon_config.current_active_instance
            name = instance.name if instance and not instance.name.isdecimal() else '未知'
            miyoushe = getattr(getattr(self.window(), 'chat_controller', None), 'miyoushe', None)
            if miyoushe is not None and miyoushe.account == idx:
                name = (miyoushe.snapshot.get('selected_role') or {}).get('nickname', name)
            self.account_label.setText(
                f'当前账号 · {name}' if instance else '未选择账号'
            )
            self.config = (
                self.ctx.app_group_manager.get_one_dragon_group_config(idx)
                if instance
                else None
            )
            self._records.clear()
            self._record_errors.clear()
            self._issues.clear()
            checker = getattr(self.ctx.run_context, 'get_application_issues', None)
            for app in self.config.app_list if self.config else []:
                if callable(checker):
                    self._issues[app.app_id] = checker(app.app_id, idx, DEFAULT_GROUP_ID)
                try:
                    self._records[app.app_id] = self.ctx.run_context.get_run_record(
                        app.app_id, idx
                    )
                except Exception:
                    self._record_errors.add(app.app_id)
            self._latest_results.clear()
            self._report_order.clear()
            history = getattr(self.ctx, 'execution_history', None)
            self.report_button.setEnabled(history is not None)
            if history is not None:
                snapshot = getattr(history, 'cached_snapshot', None)
                for order, report in enumerate(snapshot() if callable(snapshot) else history.snapshot()):
                    if report.get('id'):
                        self._report_order[report['id']] = order
                    for task in report['tasks']:
                        if task.get('instance_idx') == idx and task.get('group_id', DEFAULT_GROUP_ID) == DEFAULT_GROUP_ID:
                            self._latest_results.setdefault(task['app_id'], dict(task, report_id=report.get('id')))
            self._filter_tasks()
        except Exception:
            self.config = None
            self._filter_tasks()
            self.account_label.setText('任务配置读取失败，请重新进入页面重试')
            log.exception('任务配置读取失败')

    def _name(self, app: ApplicationGroupConfigItem) -> str:
        return app.app_name or self.ctx.run_context.get_application_name(app.app_id)

    def _status(self, app_id: str) -> str:
        """列表和详情共享当前周期状态，不重置任何记录。"""
        run = self.ctx.run_context
        if (
            run.is_busy
            and getattr(run, 'current_app_id', None) == app_id
            and getattr(run, 'current_instance_idx', None) == self._instance_idx
            and getattr(run, 'current_application', None) is None
        ):
            return '正在初始化'
        if app_id in self._record_errors:
            return '运行记录读取失败'
        if self._issues.get(app_id):
            return '待配置'
        record = self._records.get(app_id)
        statuses = {
            AppRunRecord.STATUS_WAIT: '未运行',
            AppRunRecord.STATUS_SUCCESS: '已完成',
            AppRunRecord.STATUS_FAIL: '失败',
            AppRunRecord.STATUS_RUNNING: '运行中',
        }
        return (
            statuses.get(record.run_status_under_now, '未知状态')
            if record
            else '无运行记录'
        )

    def _period(self, app_id: str) -> str:
        record = self._records.get(app_id)
        return (
            {AppRunRecordPeriod.DAILY: '每日', AppRunRecordPeriod.WEEKLY: '每周'}.get(
                record.record_period, '未提供周期'
            )
            if record
            else '未提供周期'
        )

    def _last_run(self, app_id: str) -> str:
        record = self._records.get(app_id)
        timestamp = getattr(record, 'run_time_float', 0)
        if timestamp:
            try:
                return datetime.fromtimestamp(timestamp).strftime('%m-%d %H:%M')
            except (ValueError, OSError, OverflowError, TypeError):
                return '时间记录不可用'
        return '暂无记录'

    def _description(self, app_id: str) -> str:
        """仅使用插件发现阶段提供的真实描述，不创建应用实例。"""
        manager = getattr(self.ctx, 'factory_manager', None)
        infos = getattr(manager, 'plugin_infos', [])
        return next((info.description for info in infos if info.app_id == app_id), '')

    def _filter_tasks(self, *_args: object) -> None:
        selected = self._selected_id or self._preferred_id
        scroll_position = self.task_list.verticalScrollBar().value()
        query = self.search.text().strip().casefold()
        category = self.category.currentIndex()
        visible_apps = []
        for app in self.config.app_list if self.config else []:
            record = self._records.get(app.app_id)
            period = record.record_period if record else None
            if (
                query
                and query not in self._name(app).casefold()
                and query not in app.app_id.casefold()
            ):
                continue
            if category == 1 and period != AppRunRecordPeriod.DAILY:
                continue
            if category == 2 and period != AppRunRecordPeriod.WEEKLY:
                continue
            if category == 3 and app.enabled:
                continue
            if category == 5 and not app.enabled:
                continue
            if category == 6 and (not record or record.run_status_under_now != AppRunRecord.STATUS_FAIL):
                continue
            keep_current = not _args and app.app_id == self._selected_id
            if category == 4 and not self._issues.get(app.app_id) and not keep_current:
                continue
            visible_apps.append(app)
        signals_blocked = self.task_list.blockSignals(True)
        try:
            current_ids = [
                self.task_list.item(index).data(Qt.ItemDataRole.UserRole)
                for index in range(self.task_list.count())
            ]
            rebuild = current_ids != [app.app_id for app in visible_apps]
            if rebuild:
                self.task_list.clear()
            selected_row = 0
            for index, app in enumerate(visible_apps):
                item = QListWidgetItem() if rebuild else self.task_list.item(index)
                if rebuild:
                    item.setSizeHint(QSize(0, 60))
                    item.setData(Qt.ItemDataRole.UserRole, app.app_id)
                    self.task_list.addItem(item)
                marker = '已启用' if app.enabled else '未启用'
                detail = self._name(app), self._period(app.app_id), self._status(app.app_id), app.enabled
                text = f'{detail[0]}\n{detail[2]} · {detail[1]} · {marker}'
                tooltip = f'{text}\n最近运行：{self._last_run(app.app_id)}'
                if item.text() != text:
                    item.setText(text)
                if item.toolTip() != tooltip:
                    item.setToolTip(tooltip)
                if item.data(ROW_DETAIL) != detail:
                    item.setData(ROW_DETAIL, detail)
                if app.app_id == selected:
                    selected_row = index
            if visible_apps:
                self.task_list.setCurrentRow(selected_row)
        finally:
            self.task_list.blockSignals(signals_blocked)
        self.task_list.verticalScrollBar().setValue(scroll_position)
        enabled = sum(app.enabled for app in visible_apps)
        self.group_label.setText(f'共 {len(visible_apps)} 项' if category in {3, 5} else
                                 f'已启用 {enabled} / {len(visible_apps)} 项')
        self.empty_label.setText(
            '暂无任务'
            if not self.config or not self.config.app_list
            else '没有匹配的任务'
        )
        self.empty_label.setVisible(self.task_list.count() == 0)
        if self._narrow:
            self._sync_picker()
        self._selection_changed()

    def _sync_picker(self) -> None:
        """紧凑模式从同一列表读取选择和筛选结果，避免短窗口只露出半行任务。"""
        labels = [self.task_list.item(i).text().replace('\n', '   ·   ') for i in range(self.task_list.count())]
        with QSignalBlocker(self.compact_picker):
            if labels != [self.compact_picker.itemText(i) for i in range(self.compact_picker.count())]:
                self.compact_picker.clear()
                self.compact_picker.addItems(labels)
            self.compact_picker.setCurrentIndex(self.task_list.currentRow())
        self.compact_picker.setVisible(bool(labels))

    def _selected_app(self) -> ApplicationGroupConfigItem | None:
        if (
            not self.ctx.ready_for_application
            or self.ctx.current_instance_idx != self._instance_idx
        ):
            return None
        return (
            next(
                (
                    app
                    for app in self.config.app_list
                    if app.app_id == self._selected_id
                ),
                None,
            )
            if self.config
            else None
        )

    def _selection_changed(self, *_args: object) -> None:
        item = self.task_list.currentItem()
        selected = item.data(Qt.ItemDataRole.UserRole) if item else None
        if self.config is None or not any(app.app_id == self._preferred_id for app in self.config.app_list):
            self.clear_setting_content()
            self._preferred_id = None
        if (selected is not None and (selected != self._selected_id or self._settings_key is not None)
                and self._settings_key != (self._instance_idx, selected)):
            self.clear_setting_content()
        if selected is not None:
            self._preferred_id = selected
        self._selected_id = selected
        self.settings_host.setVisible(selected is not None and self.settings_content is not None)
        app = self._selected_app()
        busy = self.ctx.run_context.is_busy
        self.task_title.setText(self._name(app) if app else '请选择任务')
        record = self._records.get(app.app_id) if app else None
        status = self._status(app.app_id) if app else ''
        self.status_label.setText(
            status if app else '选择任务查看详情'
        )
        description = self._description(app.app_id) if app else ''
        steps = TaskPreparation.STEPS.get(app.app_id, '') if app else ''
        if steps:
            description = f'{description}\n执行流程：{steps}'.strip()
        self.description_label.setText(description)
        self.show_steps.setVisible(bool(description))
        self.description_label.setVisible(bool(description) and self.show_steps.isChecked())
        self.meta_label.setText(
            f'{self._period(app.app_id)}  ·  最近运行 {self._last_run(app.app_id)}'
            if app
            else ''
        )
        self.task_icon.set_icon(
            FluentIcon.CALENDAR
            if not record or record.record_period == AppRunRecordPeriod.WEEKLY
            else FluentIcon.DATE_TIME
        )
        self.enable_switch.blockSignals(True)
        self.enable_switch.setChecked(bool(app and app.enabled))
        self.enable_switch.blockSignals(False)
        self.enable_switch.setEnabled(app is not None and not busy)
        issues = self._issues.get(app.app_id, []) if app else []
        self.preparation_label.setText(issues[0].message if issues else '')
        self.prepare_button.setText(f'处理缺项（{len(issues)}）' if len(issues) > 1 else '处理缺项')
        self.preparation_label.setToolTip('\n'.join(issue.message for issue in issues))
        self.preparation_label.setVisible(bool(issues))
        self.prepare_button.setVisible(bool(issues))
        self.prepare_button.setEnabled(bool(issues) and not busy)
        self.run_button.setEnabled(app is not None and not busy and not issues)
        self.run_button.setText('运行中，请稍候' if busy else ('请先完成配置' if issues else '运行此任务'))
        latest = self._latest_results.get(app.app_id) if app else None
        states = {'running': '运行中', 'succeeded': '已完成', 'failed': '失败', 'blocked': '未执行', 'disabled': '未启用', 'skipped': '跳过', 'stopped': '已停止', 'interrupted': '意外中断'}
        feedback = self._recent_feedback.get((self._instance_idx, app.app_id)) if app else None
        if feedback is not None and latest is not None:
            old_order = self._report_order.get(feedback.report_id)
            new_order = self._report_order.get(latest.get('report_id'))
            if old_order is not None and new_order is not None:
                newer = new_order < old_order
            else:
                try:
                    newer = datetime.fromisoformat(latest.get('updated_at', '')).timestamp() > feedback.finished_at
                except (ValueError, TypeError, OSError, OverflowError):
                    newer = False  # 旧报告无有效时间，不抹掉当前明确原因。
            if newer:
                self._recent_feedback.pop((self._instance_idx, app.app_id), None)
                if self._pending_results.get(self._instance_idx) is feedback:
                    self._pending_results.pop(self._instance_idx)
                feedback = None
        self.result_label.setText(
            f'最近执行结果 · {feedback.message}' if feedback else (
            f'最近执行结果 · {states.get(latest["state"], latest["state"])}：{latest.get("status", "")}'
            if latest else '')
        )
        apps = self.config.app_list if self.config else []
        index = apps.index(app) if app else -1
        self.up_button.setEnabled(index > 0 and not busy)
        self.down_button.setEnabled(0 <= index < len(apps) - 1 and not busy)
        manager = getattr(self.window(), 'app_setting_manager', None)
        settable = (
            manager is not None
            and app is not None
            and app.app_id in manager.settable_app_ids
        )
        scan_failed = bool(getattr(manager, "scan_errors", ())) and not settable
        self.setting_button.setEnabled(bool(settable or scan_failed) and not busy)
        key = (self._instance_idx, self._selected_id)
        failed = self._settings_error_key == key or scan_failed
        self.setting_button.setText('重试设置' if failed else '设置')
        self.setting_hint.setText(
            '设置加载失败，点击“重试设置”重新加载'
            if failed else ('' if settable else (
                '正在加载任务设置，请稍候'
                if manager is None or not getattr(manager, 'discovery_complete', True)
                else '此任务无需额外设置，直接使用当前账号和通用设置'
            ))
        )
        self.setting_hint.setVisible(bool(self.setting_hint.text()))
        self.result_label.setVisible(bool(self.result_label.text()))
        if self.settings_content is not None:
            self.settings_content.setEnabled(not busy)
        if settable and not failed and not busy and self.isVisible() and self._settings_key != key:
            inline = getattr(manager, 'show_inline_setting', None)
            if callable(inline):
                try:
                    loaded = inline(app.app_id, self, DEFAULT_GROUP_ID, self.setting_button)
                    self._settings_key = key if loaded else None
                except Exception:
                    log.exception('嵌入任务设置失败')
                    self._setting_load_failed()
        self.setting_button.setVisible(self.settings_content is None and (settable or scan_failed))
        self._sync_setting_visibility()

    def _sync_setting_visibility(self) -> None:
        """筛选暂时隐藏设置时保留草稿，但暂停该设置的监听与刷新。"""
        active = (self._page_active and self._selected_id is not None
                  and self.settings_content is not None and not self.settings_host.isHidden())
        if active == self._settings_active:
            return
        self._settings_active = active
        if isinstance(self.settings_content, BaseInterface):
            if active:
                self.settings_content.on_interface_shown()
                # 嵌入设置在首次显示时才创建按钮和表单。
                apply_settings_skin(self.settings_content)
            else:
                self.settings_content.on_interface_hidden()

    def show_setting_content(self, title: str, content: QWidget) -> None:
        """在详情下方承载原有设置，左侧列表始终可用。"""
        if content is self.settings_content:
            return
        self.clear_setting_content()
        self.settings_content = content
        self.settings_layout.addWidget(content)
        self.settings_host.setVisible(self._selected_id is not None)
        content.show()
        content.setEnabled(not self.ctx.run_context.is_busy)
        self._settings_key = (self._instance_idx, self._selected_id)
        self._sync_setting_visibility()
        if not isinstance(content, BaseInterface):
            apply_settings_skin(content)

    def clear_setting_content(self) -> None:
        """释放旧账号或旧选择的界面，实例仍由设置管理器缓存。"""
        self._settings_key = None
        self._settings_error_key = None
        if self.settings_content is None:
            return
        content = self.settings_content
        self.settings_content = None
        try:
            if self._settings_active and isinstance(content, BaseInterface):
                content.on_interface_hidden()
        finally:
            self._settings_active = False
            self.settings_layout.removeWidget(content)
            content.hide()
            content.setParent(None)

    def _setting_load_failed(self) -> None:
        """移除未完成加载的内容，当前账号和任务只允许手动重试。"""
        try:
            self.clear_setting_content()
        except Exception:
            log.exception('卸载失败的任务设置时发生异常')
        self._settings_error_key = (self._instance_idx, self._selected_id)
        self.setting_hint.setText('设置加载失败，点击“重试设置”重新加载')
        self.setting_hint.show()
        self.setting_button.setText('重试设置')
        self.setting_button.show()

    def select_task(self, app_id: str) -> bool:
        """从总览定位任务，只调整筛选与选择，不修改任务配置。"""
        self.refresh_status()
        if self.config is None or not any(
            app.app_id == app_id for app in self.config.app_list
        ):
            return False
        self.search.blockSignals(True)
        self.category.blockSignals(True)
        self.search.clear()
        self.category.setCurrentIndex(0)
        self.search.blockSignals(False)
        self.category.blockSignals(False)
        self._selected_id = app_id
        self._filter_tasks()
        self.task_list.scrollToItem(self.task_list.currentItem(), QAbstractItemView.ScrollHint.PositionAtCenter)
        return True

    def _set_enabled(self, enabled: bool) -> None:
        app = self._selected_app()
        if app is None or self.ctx.run_context.is_busy:
            self.refresh_status()
            return
        try:
            self.ctx.app_group_manager.set_one_dragon_app_enable(
                self.config, app.app_id, enabled
            )
        except Exception:
            self._error('保存任务启用状态失败')
        self.refresh_status()

    def _move_selected(self, offset: int) -> None:
        app = self._selected_app()
        if app is None or self.ctx.run_context.is_busy:
            return
        ids = [item.app_id for item in self.config.app_list]
        index = ids.index(app.app_id)
        target = index + offset
        if not 0 <= target < len(ids):
            return
        ids[index], ids[target] = ids[target], ids[index]
        try:
            self.config.set_app_order(ids)
        except Exception:
            self._error('保存任务顺序失败')
        self.refresh_status()

    def _run_selected(self) -> None:
        if self.ctx.current_instance_idx != self._instance_idx:
            self.refresh_status()
            return
        app = self._selected_app()
        if app is None:
            return
        if self.ctx.run_context.is_busy:
            self.show_info_bar('暂时无法运行', '已有任务正在运行，请等待结束')
            return
        try:
            future = self.ctx.run_context.submit_application(
                app.app_id, self._instance_idx, DEFAULT_GROUP_ID
            )
            if future is None:
                self.show_info_bar('任务未启动', '未取得运行权，或任务已不可用')
            else:
                self._watch_future(future, self._name(app), self._instance_idx, app.app_id)
        except Exception:
            self._error('提交任务失败，请查看日志')
        self.refresh_status()

    def _watch_future(
        self, future: Future[ApplicationRunResult], name: str, instance_idx: int,
        app_id: str | None = None,
    ) -> None:
        """工作线程只发信号；弱引用与销毁检查避免回调持有已关闭页面。"""
        page_ref = weakref.ref(self)
        submitted_id = app_id or self._selected_id or ''
        account_name = self.account_label.text().removeprefix('当前账号 · ') or '未知账号'

        def completed(done: Future[ApplicationRunResult]) -> None:
            run_id = None
            report_id = None
            try:
                result = done.result()
                run_id = result.run_id
                report_id = result.report_id
                outcome = {
                    'completed': '已完成', 'partial': '部分完成', 'stopped': '已停止',
                    'failed': '执行失败，请查看运行日志', 'skipped': '已跳过本次任务',
                    'not_started': '未能启动：初始化失败、超时或任务不可用，请查看运行日志',
                }.get(result.outcome, '返回未知运行结果，请查看日志')
                if result.status:
                    outcome = f'{outcome} · {result.status}'
            except CancelledError:
                outcome = '提交已取消'
            except Exception as error:
                outcome = f'执行异常：{error}'
            page = page_ref()
            if page is not None:
                # Qt 对象可能先于仍待执行的 Future 销毁。
                with contextlib.suppress(RuntimeError):
                    page._run_completed.emit(TaskFeedback(instance_idx, submitted_id,
                                                         f'{account_name} · {name}：{outcome}', run_id, report_id))

        future.add_done_callback(completed)

    def _on_run_completed(self, feedback: TaskFeedback) -> None:
        """主线程显示终态；隐藏期间保留结果，重新进入页面再提醒。"""
        self._pending_results[feedback.instance_idx] = feedback
        self._recent_feedback[(feedback.instance_idx, feedback.app_id)] = feedback
        self.refresh_status()
        if self.isVisible():
            self._show_pending_result()

    def _show_pending_result(self) -> None:
        feedback = self._pending_results.pop(self.ctx.current_instance_idx, None)
        if feedback is not None:
            self.show_info_bar('任务运行结果', feedback.message)

    def _show_setting(self) -> None:
        app = self._selected_app()
        manager = getattr(self.window(), 'app_setting_manager', None)
        if app is None or manager is None or self.ctx.run_context.is_busy:
            return
        if app.app_id not in manager.settable_app_ids:
            if getattr(manager, "scan_errors", ()):
                self.setting_hint.setText("正在重新加载任务设置，请稍候")
                self.setting_button.setEnabled(False)
                manager.discover_async()
            return
        try:
            manager.show_app_setting(
                app_id=app.app_id,
                parent=self,
                group_id=DEFAULT_GROUP_ID,
                target=self.setting_button,
            )
            self._settings_error_key = None
            self.setting_hint.clear()
            self.setting_hint.hide()
            self.setting_button.setVisible(self.settings_content is None)
        except Exception:
            self._setting_load_failed()
            self._error('打开任务设置失败')

    def on_interface_shown(self) -> None:
        if self._page_active:
            return
        self._page_active = True
        apply_control_skin(self)
        self.preparation_label.setTextColor(LIGHT_PALETTE.gold, DARK_PALETTE.gold)
        self.refresh_status()
        self._sync_setting_visibility()
        self._timer.start()
        self._show_pending_result()

    def on_interface_hidden(self) -> None:
        if not self._page_active:
            return
        self._page_active = False
        self._timer.stop()
        self._sync_setting_visibility()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.on_interface_shown()

    def hideEvent(self, event: QHideEvent) -> None:
        self.on_interface_hidden()
        super().hideEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # 详情至少预留约 640px，避免设置卡片被左右分栏挤出视口。
        narrow = self.width() < 960
        switched = narrow != self._narrow
        self._narrow = narrow
        self.content_layout.setDirection(
            QBoxLayout.Direction.TopToBottom
            if narrow
            else QBoxLayout.Direction.LeftToRight
        )
        self.sidebar.setFixedWidth(max(0, self.width() - 56) if narrow else 236)
        self.sidebar.setMaximumHeight(100 if narrow else 16777215)
        self.task_list.setVisible(not narrow)
        self.group_label.setVisible(not narrow)
        if switched and narrow:
            self._sync_picker()
        elif not narrow:
            self.compact_picker.hide()
            if switched and self.task_list.currentItem() is not None:
                self.task_list.scrollToItem(self.task_list.currentItem())
        self.filter_layout.setDirection(
            QBoxLayout.Direction.LeftToRight
            if narrow
            else QBoxLayout.Direction.TopToBottom
        )
        self.action_layout.setDirection(
            QBoxLayout.Direction.TopToBottom
            if self.width() < 500
            else QBoxLayout.Direction.LeftToRight
        )
