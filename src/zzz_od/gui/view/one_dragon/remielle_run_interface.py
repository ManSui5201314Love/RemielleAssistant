"""三月七式运行页，复用蕾米埃尔小助手运行器、热键和结束后操作。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    FluentIcon,
    PrimaryPushButton,
    PushButton,
    SubtitleLabel,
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
from one_dragon_qt.widgets.log_display_card import LogDisplayCard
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
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import apply_primary_skin

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class RemielleRunInterface(OneDragonRunInterface):
    """状态卡、运行选项与整宽日志，不重复展示任务配置列表。"""

    def __init__(self, ctx: ZContext, parent: QWidget | None = None) -> None:
        self._preflight_open: bool = False
        super().__init__(ctx, nav_text_cn='当前运行', parent=parent)

    def _init_layout(self) -> None:
        if self._init:
            return
        self._init = True
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 20, 28, 24)
        root.setSpacing(18)
        heading = RemiellePageHeader('运行', self)
        self.options_button: PushButton = PushButton('运行选项', self, FluentIcon.SETTING)
        self.options_button.clicked.connect(self._toggle_options)
        heading.add_action(self.options_button)
        root.addWidget(heading)
        card = RemielleCard(self)
        row = QHBoxLayout(card)
        row.setContentsMargins(20, 18, 20, 18)
        text = QVBoxLayout()
        self.state_text: SubtitleLabel = SubtitleLabel('准备就绪', card)
        self.run_detail: BodyLabel = BodyLabel('在「任务」中选择需要的项目，然后开始运行。', card)
        self.run_detail.setWordWrap(True)
        text.addWidget(self.state_text)
        text.addWidget(self.run_detail)
        row.addLayout(text, 1)
        self.start_btn: PrimaryPushButton = PrimaryPushButton('开始', card, FluentIcon.PLAY)
        apply_primary_skin(self.start_btn)
        self.stop_btn: PushButton = PushButton('停止', card, FluentIcon.CLOSE)
        self.start_btn.clicked.connect(self._on_start_clicked)
        self.stop_btn.clicked.connect(self._on_stop_clicked)
        row.addWidget(self.start_btn)
        row.addWidget(self.stop_btn)
        root.addWidget(card)
        self.options_widget: QWidget = super().get_widget_at_top()
        root.addWidget(self.options_widget)
        self.options_widget.hide()
        log_heading = QHBoxLayout()
        log_heading.addWidget(SubtitleLabel('实时日志', self))
        log_heading.addStretch(1)
        folder = PushButton('打开日志目录', self, FluentIcon.FOLDER)
        folder.clicked.connect(self._open_log_folder)
        clear = PushButton('清空显示', self, FluentIcon.DELETE)
        clear.clicked.connect(self._clear_log)
        log_heading.addWidget(folder)
        log_heading.addWidget(clear)
        root.addLayout(log_heading)
        self.log_card: LogDisplayCard = LogDisplayCard(self)
        self.log_card.setMinimumHeight(150)
        root.addWidget(self.log_card, 1)
        self.app_runner: AppRunner = AppRunner(self.ctx)
        self.app_runner.finished.connect(self._refresh_visible_state)

    def _toggle_options(self) -> None:
        self.options_widget.setVisible(self.options_widget.isHidden())

    def _clear_log(self) -> None:
        self.log_card.receiver.clear_logs()
        self.log_card.clear()

    def _open_log_folder(self) -> None:
        folder = Path(get_work_dir()) / '.log'
        folder.mkdir(exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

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
        super().on_context_state_changed()
        if not self._init or not self._run_page_active:
            return
        run = self.ctx.run_context
        if not self.ctx.ready_for_application:
            self.state_text.setText('正在初始化')
            self.start_btn.setEnabled(False)
        name = ''
        if run.current_app_id:
            name = (run.get_application_name(run.current_app_id)
                    if run.is_app_registered(run.current_app_id)
                    else getattr(run.current_application, 'op_name', '') or run.current_app_id)
        if run.is_busy:
            self.run_detail.setText(name or '正在准备或结束当前任务，请稍候。')
        else:
            result = run.last_run_result
            outcome = {
                RunFinishReason.COMPLETED: '上次运行已完成', RunFinishReason.FAILED: '上次运行失败，请查看日志',
                RunFinishReason.STOPPED: '上次运行已停止', RunFinishReason.NOT_STARTED: '上次任务未能启动',
            }
            detail = outcome.get(result.finish_reason, '') if result else '任务在「任务」页配置，定时执行在「定时计划」中管理。'
            application_result = getattr(run, 'last_application_result', None)
            has_skips = (application_result is not None and isinstance(application_result.data, dict)
                         and bool(application_result.data.get('skipped_instances') or application_result.data.get('skipped_apps')))
            if (result and (result.finish_reason == RunFinishReason.FAILED
                            or (result.finish_reason == RunFinishReason.COMPLETED and has_skips))
                    and application_result is not None and application_result.status):
                detail = str(application_result.status)
            if result and result.finish_reason == RunFinishReason.COMPLETED:
                display = {'failed': '未取得成功结果，请查看运行报告', 'skipped': '上次运行没有执行任务',
                           'partial': '上次运行部分完成'}
                state = getattr(result, 'outcome', None)
                if state in display:
                    detail = display[state]
                    if has_skips and state != 'failed' and application_result.status:
                        detail += f' · {application_result.status}'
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
