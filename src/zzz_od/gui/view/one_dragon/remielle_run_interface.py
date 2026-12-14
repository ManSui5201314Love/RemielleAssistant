"""三月七式运行页，复用蕾米埃尔小助手运行器、热键和结束后操作。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CheckBox,
    FluentIcon,
    PrimaryPushButton,
    PushButton,
    SearchLineEdit,
    SubtitleLabel,
    ToolButton,
)

from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_context import (
    RunFinishReason,
)
from one_dragon.utils.log_utils import log
from one_dragon.utils.os_utils import get_work_dir
from one_dragon_qt.view.app_run_interface import AppRunner
from one_dragon_qt.view.one_dragon.one_dragon_run_interface import OneDragonRunInterface
from one_dragon_qt.widgets.page_stack_wrapper import PageStackWrapper
from one_dragon_qt.widgets.pivot_navi_interface import PivotNavigatorInterface
from zzz_od.gui.dialog.pre_flight_check_dialog import (
    PreFlightAction,
    PreFlightCheckDialog,
    check_pre_flight,
)
from zzz_od.gui.services.preparation_navigation import (
    open_preparation_issue,
    selected_issue_index,
)
from zzz_od.gui.view.setting.settings_rows import style_rows
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import RemielleIconBadge, apply_control_skin
from zzz_od.gui.widgets.run_log_view import RunLogView
from zzz_od.gui.widgets.run_task_view import RunTaskView

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_run_state import (
        ApplicationRunResult,
        TaskOutcome,
    )
    from zzz_od.context.zzz_context import ZContext


class RemielleRunInterface(OneDragonRunInterface):
    """运行控制、只读执行明细与本地日志。"""

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        self._preflight_open: bool = False
        super().__init__(ctx, nav_text_cn='当前运行', parent=parent)

    def _init_layout(self) -> None:
        if self._init:
            return
        self._init = True
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 20, 28, 24)
        root.setSpacing(14)
        heading = RemiellePageHeader('运行', self)
        self.report_button = PushButton('运行报告', self, FluentIcon.DOCUMENT)
        self.report_button.clicked.connect(self._show_report)
        self.report_button.setEnabled(getattr(self.ctx, 'execution_history', None) is not None)
        heading.add_action(self.report_button)
        self.options_button: PushButton = PushButton('运行选项', self, FluentIcon.SETTING)
        self.options_button.clicked.connect(self._toggle_options)
        heading.add_action(self.options_button)
        root.addWidget(heading)
        card = RemielleCard(self, hero=True)
        row = QHBoxLayout(card)
        row.setContentsMargins(20, 18, 20, 18)
        row.setSpacing(12)
        self.status_icon = RemielleIconBadge(FluentIcon.PLAY, card)
        row.addWidget(self.status_icon)
        text = QVBoxLayout()
        self.state_text: SubtitleLabel = SubtitleLabel('准备就绪', card)
        self.run_detail: BodyLabel = BodyLabel('', card)
        self.run_detail.setTextFormat(Qt.TextFormat.PlainText)
        self.run_detail.setWordWrap(True)
        text.addWidget(self.state_text)
        text.addWidget(self.run_detail)
        row.addLayout(text, 1)
        self.start_btn: PrimaryPushButton = PrimaryPushButton('开始', card, FluentIcon.PLAY)
        self._display_account = self.ctx.current_instance_idx
        self._log_run_id: str | None = None
        self.stop_btn: PushButton = PushButton('停止', card, FluentIcon.CLOSE)
        self.start_btn.clicked.connect(self._on_start_clicked)
        self.stop_btn.clicked.connect(self._on_stop_clicked)
        row.addWidget(self.start_btn)
        row.addWidget(self.stop_btn)
        root.addWidget(card)
        self.options_widget: QWidget = super().get_widget_at_top()
        style_rows(self.options_widget)
        root.addWidget(self.options_widget)
        self.options_widget.hide()
        body = QHBoxLayout()
        body.setSpacing(20)
        self.tasks = RunTaskView(self.ctx, self)
        self.tasks.report_requested.connect(self._show_report)
        body.addWidget(self.tasks, 2)
        logs = QVBoxLayout()
        logs.setSpacing(10)
        log_heading = QHBoxLayout()
        log_heading.addWidget(SubtitleLabel('实时日志', self))
        log_heading.addStretch(1)
        self.log_search = SearchLineEdit(self)
        self.log_search.setAccessibleName('搜索日志')
        self.log_search.setPlaceholderText('搜索日志')
        self.log_search.setMinimumWidth(105)
        self.log_search.setMaximumWidth(240)
        self.warnings = CheckBox('仅警告和错误', self)
        log_heading.addWidget(self.log_search)
        log_heading.addWidget(self.warnings)
        folder = ToolButton(FluentIcon.FOLDER, self)
        folder.setToolTip('打开日志目录')
        folder.setAccessibleName('打开日志目录')
        folder.clicked.connect(self._open_log_folder)
        clear = ToolButton(FluentIcon.DELETE, self)
        clear.setToolTip('清空显示')
        clear.setAccessibleName('清空显示')
        clear.clicked.connect(self._clear_log)
        log_heading.addWidget(folder)
        log_heading.addWidget(clear)
        logs.addLayout(log_heading)
        self.log_card = RunLogView(self)
        self.log_card.setMinimumHeight(150)
        self.log_search.textChanged.connect(self._filter_log)
        self.warnings.toggled.connect(self._filter_log)
        logs.addWidget(self.log_card, 1)
        body.addLayout(logs, 5)
        root.addLayout(body, 1)
        apply_control_skin(self)
        self.app_runner: AppRunner = AppRunner(self.ctx)
        self.app_runner.finished.connect(self._refresh_visible_state)

    def _filter_log(self) -> None:
        self.log_card.set_filter(self.log_search.text(), self.warnings.isChecked())

    def _show_report(self, report_id: str = '', task: TaskOutcome | None = None) -> None:
        from zzz_od.gui.dialog.execution_report_dialog import ExecutionReportDialog

        dialog = ExecutionReportDialog(self.ctx.execution_history, self.window(), ctx=self.ctx)
        try:
            if task is not None and not dialog.select_task(report_id, task):
                self.show_info_bar('没有找到这项记录', '请打开运行报告，检查该轮次是否已保存或已过期。')
                return
            dialog.configure_requested.connect(self._open_preparation_issue)
            dialog.exec()
        finally:
            dialog.deleteLater()
            self._refresh_visible_state()

    def on_interface_hidden(self) -> None:
        super().on_interface_hidden()
        if self._init:
            self.tasks.invalidate()

    def _toggle_options(self) -> None:
        self.options_widget.setVisible(self.options_widget.isHidden())

    def _clear_log(self) -> None:
        self.log_card.receiver.clear_logs()
        self.log_card.clear()

    def _open_log_folder(self) -> None:
        folder = Path(get_work_dir()) / '.log'
        try:
            folder.mkdir(exist_ok=True)
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                return
        except OSError:
            log.exception('无法访问日志目录')
        self.show_info_bar('未能打开日志目录', '请检查目录是否可用及当前权限。')

    def _init_app_list(self) -> None:
        """列表编辑统一由任务页承担。"""

    def _refresh_visible_app_cards(self) -> None:
        """运行页没有第二份任务卡片。"""

    def _update_setting_btn_visibility(self) -> None:
        """设置入口集中在任务详情中。"""

    def _refresh_app_config(self) -> None:
        if self.ctx.ready_for_application:
            super()._refresh_app_config()

    def _can_start_application(self) -> bool:
        return self.ctx.ready_for_application and super()._can_start_application()

    def run_app(self) -> None:
        """按钮、快捷键和总览入口在启动前共用缺项提示。"""
        if self._preflight_open or not self._can_start_application():
            return
        run = self.ctx.run_context
        instance_idx = self.ctx.current_instance_idx
        stop_generation = run.stop_generation
        self._preflight_open = True
        try:
            common = check_pre_flight(self.ctx)
            issues = ([ApplicationIssue('common_prerequisite', message, 'one_dragon', route, sub)
                       for message, route, sub in common]
                      if common else run.get_group_issues(instance_idx, 'one_dragon'))
            if issues:
                allow_skip = not common and all(issue.can_skip_task for issue in issues)
                labels = [f'{run.get_application_name(issue.app_id) if run.is_app_registered(issue.app_id) else issue.app_id}：{issue.message}'
                          for issue in issues]
                dialog = PreFlightCheckDialog(labels, self, allow_skip=allow_skip)
                choice = dialog.exec()
                if (instance_idx != self.ctx.current_instance_idx or stop_generation != run.stop_generation
                        or run.is_busy):
                    self.show_info_bar('运行已取消', '账号或运行状态已改变，请重新检查后启动。')
                    return
                if choice == PreFlightAction.CONFIGURE:
                    selected = selected_issue_index(dialog, len(issues))
                    if selected >= 0:
                        self._open_preparation_issue(issues[selected])
                    return
                if choice != PreFlightAction.CONTINUE or not allow_skip:
                    return
            if instance_idx != self.ctx.current_instance_idx or stop_generation != run.stop_generation:
                self.show_info_bar('运行已取消', '账号或运行状态已改变，请重新检查后启动。')
                return
            super().run_app()
        except Exception:
            log.exception('运行前检查失败')
            self.show_info_bar('无法完成运行前检查', '请检查任务配置和运行日志后重试。')
        finally:
            self._preflight_open = False

    def _open_preparation_issue(self, issue: ApplicationIssue) -> None:
        """复用任务选择与现有配置路由，不另建设置页面。"""
        if not open_preparation_issue(self, self.ctx, issue):
            self.show_info_bar('配置页暂不可用', '请在任务或资源管理页面处理提示的缺项。')

    def on_context_state_changed(self) -> None:
        if not self._init or not self._run_page_active:
            return
        run = self.ctx.run_context
        if self._display_account != self.ctx.current_instance_idx:
            self._display_account = self.ctx.current_instance_idx
            self._clear_log()
            self.log_search.clear()
            self.warnings.setChecked(False)
            self._log_run_id = None
            self.tasks.reset_account()
            self.run_detail.clear()
            self.state_text.setText('正在读取任务…')
            self.start_btn.setEnabled(False)
        frame = run.monitor_frame()
        if frame is None:
            return
        run_id = frame.run_id or getattr(frame.last_run_result, 'run_id', None)
        if run_id and run_id != self._log_run_id:
            self._clear_log()
            self._log_mode = None
            self._log_run_id = run_id
        elif run_id and frame.is_busy and self._log_mode is None:
            # 同一次运行切回页面，按暂停后恢复处理，保留已显示的日志。
            self.log_card.pause()
        self._sync_run_controls(frame, show_status=frame.is_busy)
        self.tasks.refresh(frame)
        if not self.ctx.ready_for_application:
            self.state_text.setText('正在初始化')
            self.start_btn.setEnabled(False)
            self.run_detail.hide()
            return
        self.run_detail.show()
        if frame.is_busy:
            self.status_icon.set_icon(FluentIcon.PAUSE if frame.is_context_pause else FluentIcon.PLAY)
            current_id = next((item.app_id for item in frame.tasks if item.instance_idx == self.ctx.current_instance_idx
                               and item.state == 'running'), frame.current_app_id)
            name = ''
            if current_id:
                name = (run.get_application_name(current_id) if run.is_app_registered(current_id)
                        else getattr(run.current_application, 'op_name', '') or current_id)
            self.run_detail.setText(name or '正在准备或结束当前任务，请稍候。')
        else:
            self._show_last_result(frame.last_run_result)

    def _show_last_result(self, result: ApplicationRunResult | None) -> None:
        account = self.ctx.current_instance_idx
        records = getattr(result, 'task_results', ())
        local = [task for task in records if task.instance_idx == account and task.state != 'disabled']
        if result is None or (getattr(result, 'instance_idx', None) not in (account, None) and not local):
            self.status_icon.set_icon(FluentIcon.PLAY)
            self.state_text.setText('准备就绪')
            self.run_detail.setText(self.tasks.plan_summary)
            return

        state = getattr(result, 'outcome', None) or result.finish_reason.value.lower()
        issues = self.tasks.issue_count
        titles = {'failed': '上次运行失败', 'stopped': '上次运行已停止', 'not_started': '上次任务未能启动'}
        self.status_icon.set_icon(FluentIcon.INFO if issues or state in titles else FluentIcon.ACCEPT)
        self.state_text.setText(f'有 {issues} 项待处理' if issues else titles.get(state, '准备就绪'))
        if any(item.instance_idx != account for item in records):
            # 总状态来自整轮，逐项原因只向当前账号展示。
            overall = {'completed': '已完成', 'partial': '部分完成', 'skipped': '未执行',
                       'failed': '有任务失败', 'stopped': '已停止', 'not_started': '未启动'}
            count = sum(item.state == 'succeeded' for item in local)
            self.run_detail.setText(f'本账号完成 {count} 项 · 整轮{overall.get(state, "结果待核对")}')
            return

        detail = {
            'completed': '上次运行已完成', 'failed': '上次运行失败，请查看日志',
            'stopped': '上次运行已停止', 'not_started': '上次任务未能启动',
            'skipped': '上次运行没有执行任务', 'partial': '上次运行部分完成',
        }.get(state, '请查看运行报告')
        # 兼容早期没有 operation_result 字段的运行器。新结果明确为空时不能借用上一轮。
        operation = getattr(result, 'operation_result', getattr(self.ctx.run_context, 'last_application_result', None))
        data = operation.data if operation and isinstance(operation.data, dict) else {}
        if result.finish_reason == RunFinishReason.COMPLETED and state == 'failed':
            detail = '未取得成功结果，请查看运行报告'
        elif result.finish_reason == RunFinishReason.FAILED and operation and operation.status:
            detail = str(operation.status)
        elif result.finish_reason == RunFinishReason.COMPLETED and (data.get('skipped_instances') or data.get('skipped_apps')):
            if operation.status:
                detail = f'{detail} · {operation.status}' if state in ('partial', 'skipped') else str(operation.status)
        self.run_detail.setText(detail)

    def _on_stop_clicked(self) -> None:
        controller = getattr(self.window(), 'schedule_controller', None)
        if controller is not None:
            controller.stop_all()
        else:
            super()._on_stop_clicked()


class RemielleRunNavigator(PivotNavigatorInterface):
    """保留原运行路由与设置页面栈。"""

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        self.ctx: ZContext = ctx
        super().__init__('one_dragon_interface', '运行', FluentIcon.COMMAND_PROMPT, parent)
        self.pivot.hide()

    def create_sub_interface(self) -> None:
        self.run_page: RemielleRunInterface = RemielleRunInterface(self.ctx)
        self.add_sub_interface(self.run_page, enable_page_stack=True)

    def on_interface_shown(self) -> None:
        if self.ctx.signal.start_onedragon:
            wrapper = self.stacked_widget.currentWidget()
            if isinstance(wrapper, PageStackWrapper):
                wrapper.reset_to_root()
        super().on_interface_shown()
