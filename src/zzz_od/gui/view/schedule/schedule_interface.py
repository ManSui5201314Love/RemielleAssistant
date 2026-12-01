from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from PySide6.QtCore import QDate, Qt, QTime, QTimer
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QDateEdit, QFormLayout, QTimeEdit, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    CheckBox,
    ComboBox,
    FlowLayout,
    FluentIcon,
    LineEdit,
    MessageBox,
    MessageBoxBase,
    PrimaryPushButton,
    PushButton,
    ScrollArea,
    SubtitleLabel,
    TitleLabel,
    isDarkTheme,
    qconfig,
)

from one_dragon.base.config.schedule_config import ScheduleTask
from one_dragon.base.operation.application.application_const import ONE_DRAGON_APP_ID
from one_dragon_qt.widgets.base_interface import BaseInterface

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


STATUS_TEXT = {
    'queued': '排队中', 'running': '运行中', 'success': '已完成', 'completed': '已完成',
    'failed': '失败', 'cancelled': '已取消', 'skipped': '已跳过',
    'expired': '已过期', 'interrupted': '已中断',
}
WEEKDAYS = ('周一', '周二', '周三', '周四', '周五', '周六', '周日')


def available_targets(ctx: ZContext) -> dict[str, str]:
    """只提供现有运行系统允许用户启动的应用。"""
    result = {ONE_DRAGON_APP_ID: '蕾米埃尔小助手 · 日常任务'}
    for app_id in ctx.run_context.standalone_apps:
        if app_id == ONE_DRAGON_APP_ID:
            continue
        if ctx.run_context.is_app_standalone_available(app_id):
            result[app_id] = ctx.run_context.get_application_name(app_id) or app_id
    return result


class ScheduleEditor(MessageBoxBase):
    """校验并持久化成功后才关闭，保存失败保留用户输入。"""

    def __init__(self, ctx: ZContext, controller: Any, task: ScheduleTask | None = None,
                 duplicate: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx: ZContext = ctx
        self.controller: Any = controller
        self.original: ScheduleTask | None = task
        self.duplicate: bool = duplicate
        self.saved_task: ScheduleTask | None = None
        self.viewLayout.addWidget(SubtitleLabel('编辑定时计划' if task and not duplicate else '新建定时计划', self))
        self.form_widget: QWidget = QWidget(self)
        form = QFormLayout(self.form_widget)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(10)
        self.name_edit: LineEdit = LineEdit(self)
        self.name_edit.setPlaceholderText('例如：晚间日常')
        self.account_combo: ComboBox = ComboBox(self)
        for instance in ctx.one_dragon_config.instance_list:
            self.account_combo.addItem(instance.name, userData=instance.idx)
        self.target_combo: ComboBox = ComboBox(self)
        for app_id, name in available_targets(ctx).items():
            self.target_combo.addItem(name, userData=app_id)
        self.repeat_combo: ComboBox = ComboBox(self)
        for text, value in (('每天', 'daily'), ('每周', 'weekly'), ('仅一次', 'once')):
            self.repeat_combo.addItem(text, userData=value)
        self.time_edit: QTimeEdit = QTimeEdit(QTime(4, 0), self)
        self.time_edit.setDisplayFormat('HH:mm')
        self.time_edit.setMinimumHeight(32)
        self.date_edit: QDateEdit = QDateEdit(QDate.currentDate(), self)
        self.date_edit.setDisplayFormat('yyyy-MM-dd')
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setMinimumHeight(32)
        self.week_widget: QWidget = QWidget(self)
        week_layout = FlowLayout(self.week_widget, needAni=False)
        week_layout.setContentsMargins(0, 0, 0, 0)
        self.week_checks: list[CheckBox] = []
        for text in WEEKDAYS:
            checkbox = CheckBox(text, self.week_widget)
            checkbox.setChecked(True)
            self.week_checks.append(checkbox)
            week_layout.addWidget(checkbox)
        self.policy_combo: ComboBox = ComboBox(self)
        self.policy_combo.addItem('忙碌时排队', userData='queue')
        self.policy_combo.addItem('忙碌时跳过', userData='skip')
        self.enabled_check: CheckBox = CheckBox('启用计划', self)
        self.enabled_check.setChecked(True)
        for label, widget in (('名称', self.name_edit), ('账号', self.account_combo),
                              ('运行目标', self.target_combo), ('重复方式', self.repeat_combo),
                              ('执行时间', self.time_edit), ('执行日期', self.date_edit),
                              ('星期', self.week_widget), ('冲突处理', self.policy_combo),
                              ('', self.enabled_check)):
            form.addRow(label, widget)
        self.viewLayout.addWidget(self.form_widget)
        self.error_label: BodyLabel = BodyLabel('', self)
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.viewLayout.addWidget(self.error_label)
        self.yesButton.setText('保存')
        self.cancelButton.setText('取消')
        self.widget.setMinimumWidth(360)
        self.repeat_combo.currentIndexChanged.connect(self._update_repeat)
        if task:
            self.name_edit.setText(f'{task.name}（副本）' if duplicate else task.name)
            self.account_combo.setCurrentIndex(self.account_combo.findData(task.instance_idx))
            self.target_combo.setCurrentIndex(self.target_combo.findData(task.app_id))
            self.repeat_combo.setCurrentIndex(self.repeat_combo.findData(task.repeat))
            self.time_edit.setTime(QTime.fromString(task.time, 'HH:mm'))
            if task.date:
                self.date_edit.setDate(QDate.fromString(task.date, 'yyyy-MM-dd'))
            for day, checkbox in enumerate(self.week_checks, 1):
                checkbox.setChecked(day in task.weekdays)
            self.policy_combo.setCurrentIndex(self.policy_combo.findData(task.busy_policy))
            self.enabled_check.setChecked(task.enabled)
        else:
            active = ctx.one_dragon_config.current_active_instance
            if active is not None:
                self.account_combo.setCurrentIndex(self.account_combo.findData(active.idx))
        self._update_repeat()
        self._apply_editor_theme()
        qconfig.themeChanged.connect(self._apply_editor_theme)

    def _apply_editor_theme(self) -> None:
        """让原生日期、时间与表单标签跟随 Fluent 主题。"""
        foreground = '#f3f3f3' if isDarkTheme() else '#202020'
        background = '#333333' if isDarkTheme() else '#ffffff'
        border = '#5b5b5b' if isDarkTheme() else '#d1d1d1'
        self.form_widget.setStyleSheet(
            f'QLabel {{ color: {foreground}; background: transparent; }}'
        )
        for editor in (self.time_edit, self.date_edit):
            editor.setStyleSheet(
                f'QDateTimeEdit {{ color: {foreground}; background: {background};'
                f' border: 1px solid {border}; border-radius: 5px; padding: 4px 10px; }}'
                'QDateTimeEdit:focus { border-bottom: 2px solid #a983c9; }'
                f'QCalendarWidget QWidget {{ color: {foreground}; background: {background}; }}'
            )

    def _update_repeat(self) -> None:
        repeat = self.repeat_combo.currentData()
        self.week_widget.setVisible(repeat == 'weekly')
        self.date_edit.setVisible(repeat == 'once')
        form = self.form_widget.layout()
        form.labelForField(self.week_widget).setVisible(repeat == 'weekly')
        form.labelForField(self.date_edit).setVisible(repeat == 'once')

    def build_task(self) -> ScheduleTask:
        """每次保存重新核对账号与目标，防止编辑期间配置已改变。"""
        instance_idx = self.account_combo.currentData()
        app_id = self.target_combo.currentData()
        if instance_idx not in {instance.idx for instance in self.ctx.one_dragon_config.instance_list}:
            raise ValueError('请选择仍然存在的账号')
        if app_id not in available_targets(self.ctx):
            raise ValueError('请选择仍然可用的运行目标')
        repeat = self.repeat_combo.currentData()
        enabled = self.enabled_check.isChecked()
        time = self.time_edit.time().toString('HH:mm')
        date = self.date_edit.date().toString('yyyy-MM-dd') if repeat == 'once' else None
        if enabled and repeat == 'once' and datetime.fromisoformat(f'{date}T{time}') <= datetime.now():
            raise ValueError('启用的一次性计划必须选择未来时间')
        values = {
            'name': self.name_edit.text().strip(), 'instance_idx': instance_idx, 'app_id': app_id,
            'repeat': repeat, 'time': time, 'date': date, 'enabled': enabled,
            'weekdays': [day for day, checkbox in enumerate(self.week_checks, 1) if checkbox.isChecked()],
            'busy_policy': self.policy_combo.currentData(),
        }
        if self.original is not None and not self.duplicate:
            current = next((task for task in self.controller.service.tasks if task.id == self.original.id), None)
            if current is None:
                raise ValueError('此计划已经被删除，请取消编辑并重新加载列表')
            # 编辑期间定时器仍会更新执行记录，保存时使用最新记录避免恢复旧时间槽。
            return replace(current, **values)
        return ScheduleTask(id=str(uuid4()), group_id=self.original.group_id if self.original else 'one_dragon', **values)

    def validate(self) -> bool:
        try:
            task = self.build_task()
        except ValueError as error:
            self.error_label.setText(str(error))
            self.error_label.show()
            return False
        if not self.controller.upsert(task):
            self.error_label.setText(self.controller.error_message or '保存失败，请检查配置后重试')
            self.error_label.show()
            return False
        self.saved_task = task
        return True


class ScheduleTaskCard(CardWidget):
    """计划摘要与直接作用于该计划的操作。"""

    def __init__(self, page: ScheduleInterface, task: ScheduleTask) -> None:
        super().__init__(page)
        self.task: ScheduleTask = task
        self.page: ScheduleInterface = page
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)
        self.enabled_check: CheckBox = CheckBox(task.name, self)
        self.enabled_check.setChecked(task.enabled)
        self.enabled_check.clicked.connect(lambda checked: page._invoke(page.controller.set_enabled, task.id, checked))
        layout.addWidget(self.enabled_check)
        names = {instance.idx: instance.name for instance in page.ctx.one_dragon_config.instance_list}
        targets = available_targets(page.ctx)
        account = names.get(task.instance_idx, f'账号已删除（{task.instance_idx}）')
        target = targets.get(task.app_id, f'目标不可用（{task.app_id}）')
        period = {'daily': '每天', 'weekly': '每周 ' + '、'.join(WEEKDAYS[day - 1] for day in task.weekdays),
                  'once': task.date or ''}[task.repeat]
        self.summary_label: BodyLabel = BodyLabel(
            f'{account}  ·  {target}\n{period} {task.time}  ·  忙碌时{"排队" if task.busy_policy == "queue" else "跳过"}', self
        )
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)
        self.status_label: CaptionLabel = CaptionLabel('', self)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        actions = FlowLayout(needAni=False)
        actions.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(actions)
        self.buttons: dict[str, PushButton] = {}
        for text, callback in (
            ('编辑', lambda: page.open_editor(task)),
            ('复制', lambda: page.open_editor(task, duplicate=True)),
            ('立即运行', lambda: page._invoke(page.controller.run_now, task.id)),
            ('取消排队', lambda: page._invoke(page.controller.cancel_pending, task.id)),
            ('删除', lambda: page.confirm_delete(task)),
        ):
            button = PushButton(text, self)
            button.clicked.connect(callback)
            actions.addWidget(button)
            self.buttons[text] = button
        self.refresh_state()

    def refresh_state(self) -> None:
        """只更新时间与运行按钮，不销毁用户正在操作的卡片。"""
        task = self.task
        next_run = self.page.controller.service.next_run(task, datetime.now())
        next_text = next_run.strftime('%m-%d %H:%M') if next_run else ('已停用' if not task.enabled else '无后续时间')
        self.status_label.setText(
            f'下次：{next_text}  ·  最近：{STATUS_TEXT.get(task.last_status, task.last_status or "尚未运行")}\n'
            f'{task.last_message or "暂无运行记录"}'
        )
        self.buttons['取消排队'].setEnabled(task.last_status == 'queued')
        self.buttons['立即运行'].setEnabled(
            task.id != self.page.controller.service.running_task_id and task.last_status != 'queued'
        )


class ScheduleInterface(BaseInterface):
    """全局定时计划管理；不持有第二套运行或配置状态。"""

    def __init__(self, ctx: ZContext, controller: Any, parent: QWidget | None = None) -> None:
        super().__init__('schedule_interface', '定时计划', FluentIcon.CALENDAR, parent)
        self.ctx: ZContext = ctx
        self.controller: Any = controller
        self.cards: list[ScheduleTaskCard] = []
        self._card_snapshot: tuple | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = ScrollArea(self)
        scroll.enableTransparentBackground()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(scroll)
        content.setObjectName('schedule_content')
        content.setStyleSheet('#schedule_content { background: transparent; }')
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)
        layout.addWidget(TitleLabel('定时计划', content))
        explanation = BodyLabel('程序保持开启才会按时运行，错过时段不补跑。计划按电脑本地时间执行。', content)
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        toolbar = FlowLayout(needAni=False)
        layout.addLayout(toolbar)
        self.new_button: PrimaryPushButton = PrimaryPushButton('新建计划', content, FluentIcon.ADD)
        self.new_button.clicked.connect(lambda: self.open_editor())
        toolbar.addWidget(self.new_button)
        self.pause_button: PushButton = PushButton('暂停', content)
        self.stop_button: PushButton = PushButton('停止全部', content)
        self.cancel_button: PushButton = PushButton('取消全部排队', content)
        self.reload_button: PushButton = PushButton('重新加载', content)
        for button, callback in ((self.pause_button, controller.toggle_pause), (self.stop_button, controller.stop_all),
                                 (self.cancel_button, controller.cancel_pending), (self.reload_button, controller.reload)):
            button.clicked.connect(lambda _checked=False, action=callback: self._invoke(action))
            toolbar.addWidget(button)
        self.running_label: BodyLabel = BodyLabel('', content)
        layout.addWidget(self.running_label)
        self.error_label: BodyLabel = BodyLabel('', content)
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)
        self.empty_label: BodyLabel = BodyLabel('还没有定时计划。点击“新建计划”选择账号和运行时间。', content)
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label)
        self.cards_layout: QVBoxLayout = QVBoxLayout()
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(12)
        layout.addLayout(self.cards_layout)
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        self.timer: QTimer = QTimer(self)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(self.refresh)
        controller.changed.connect(self.refresh)
        controller.error.connect(self._show_error)
        self.refresh()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))

    def _invoke(self, action: Callable, *args: Any) -> Any:
        result = action(*args)
        self._show_error(self.controller.error_message or ('操作失败，请重试' if result is False else ''))
        self.refresh()
        return result

    def refresh(self) -> None:
        tasks = self.controller.service.tasks
        self.new_button.setEnabled(getattr(self.ctx, 'ready_for_application', True))
        snapshot = (
            tasks,
            tuple((instance.idx, instance.name) for instance in self.ctx.one_dragon_config.instance_list),
            tuple(available_targets(self.ctx).items()),
        )
        if snapshot != self._card_snapshot:
            while self.cards_layout.count():
                widget = self.cards_layout.takeAt(0).widget()
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
            self.cards = [ScheduleTaskCard(self, task) for task in tasks]
            for card in self.cards:
                self.cards_layout.addWidget(card)
            self._card_snapshot = deepcopy(snapshot)
        for card in self.cards:
            card.refresh_state()
        self.empty_label.setVisible(not tasks)
        run = self.ctx.run_context
        self.running_label.setText(f'当前状态：{run.run_status_text}  ·  排队 {self.controller.service.pending_count} 项')
        self.pause_button.setText('继续' if run.is_context_pause else '暂停')
        self.pause_button.setEnabled(run.is_context_running or run.is_context_pause)
        self.stop_button.setEnabled(run.is_busy or bool(self.controller.service.pending_count))
        self.cancel_button.setEnabled(bool(self.controller.service.pending_count))
        if self.controller.error_message:
            self._show_error(self.controller.error_message)

    def open_editor(self, task: ScheduleTask | None = None, duplicate: bool = False) -> None:
        dialog = ScheduleEditor(self.ctx, self.controller, task, duplicate, self.window())
        dialog.exec()

    def confirm_delete(self, task: ScheduleTask) -> None:
        dialog = MessageBox('删除定时计划', f'确定删除“{task.name}”？等待中的该计划也会取消。', self.window())
        dialog.yesButton.setText('删除')
        dialog.cancelButton.setText('保留')
        if dialog.exec():
            self._invoke(self.controller.remove, task.id)

    def on_interface_shown(self) -> None:
        self.refresh()
        self.timer.start()

    def on_interface_hidden(self) -> None:
        self.timer.stop()

    def hideEvent(self, event: QHideEvent) -> None:
        self.timer.stop()
        super().hideEvent(event)
