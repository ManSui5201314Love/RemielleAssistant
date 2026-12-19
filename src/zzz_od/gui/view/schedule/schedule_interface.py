from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from PySide6.QtCore import QDate, QPointF, Qt, QTime, QTimer
from PySide6.QtGui import QColor, QHideEvent, QPainter, QPaintEvent, QPen, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QBoxLayout,
    QDateEdit,
    QFormLayout,
    QHBoxLayout,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    CheckBox,
    ComboBox,
    FlowLayout,
    FluentIcon,
    LineEdit,
    MessageBox,
    MessageBoxBase,
    PrimaryPushButton,
    PushButton,
    RoundMenu,
    ScrollArea,
    SearchLineEdit,
    StrongBodyLabel,
    SubtitleLabel,
    TitleLabel,
    TransparentTogglePushButton,
    TransparentToolButton,
    isDarkTheme,
    qconfig,
)

from one_dragon.base.config.schedule_config import ScheduleTask
from one_dragon.base.operation.application.application_const import ONE_DRAGON_APP_ID
from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.gui.widgets.remielle_card import RemielleCard
from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    apply_control_skin,
    apply_primary_skin,
    skin_palette,
    translucent,
)

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


STATUS_TEXT = {
    'queued': '排队中', 'running': '运行中', 'success': '已完成', 'completed': '已完成',
    'failed': '失败', 'cancelled': '已取消', 'skipped': '已跳过',
    'partial': '部分完成',
    'expired': '已过期', 'interrupted': '已中断',
}
WEEKDAYS = ('周一', '周二', '周三', '周四', '周五', '周六', '周日')


def available_targets(ctx: ZContext) -> dict[str, str]:
    """只提供现有运行系统允许用户启动的应用。"""
    result = {ONE_DRAGON_APP_ID: '每日任务'}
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
        apply_primary_skin(self.yesButton)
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
            if widget is self.repeat_combo:
                form.addRow(SubtitleLabel('时间安排', self))
            form.addRow(label, widget)
        self.viewLayout.addWidget(self.form_widget)
        self.error_label: BodyLabel = BodyLabel('', self)
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.viewLayout.addWidget(self.error_label)
        self.yesButton.setText('保存')
        self.cancelButton.setText('取消')
        self.widget.setMinimumWidth(440)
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
        apply_control_skin(self)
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


class ScheduleDial(QWidget):
    """静态表盘表示实际计划时间，文字保留 24 小时制。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedSize(58, 58)
        self.moment = QTime()
        self.active = False
        qconfig.themeChangedFinished.connect(self.update)

    def display(self, value: str, active: bool) -> None:
        moment = QTime.fromString(value, 'HH:mm')
        if (moment, active) != (self.moment, self.active):
            self.moment, self.active = moment, active
            self.setAccessibleName(f'计划时间 {value}')
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self.moment.isValid():
            return
        palette = skin_palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(29, 29)
        accent = palette.rose if self.active else palette.muted
        painter.setPen(QPen(QColor(accent), 1.5))
        painter.setBrush(translucent(accent, 24))
        painter.drawEllipse(QPointF(), 26, 26)
        for i in range(12):
            painter.drawLine(0, -22, 0, -19 if i % 3 == 0 else -21)
            painter.rotate(30)
        minutes = self.moment.minute()
        for angle, length, color, width in (
            (self.moment.hour() * 30 + minutes * .5, 12, accent, 3),
            (minutes * 6, 17, palette.rose if self.active else accent, 2),
        ):
            painter.save()
            painter.rotate(angle)
            pen = QPen(QColor(color), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(0, 1, 0, -length)
            painter.restore()


class ScheduleTaskCard(RemielleCard):
    """以时间和运行目标为重点，更新状态时保留控件与当前焦点。"""

    def __init__(self, page: ScheduleInterface, task: ScheduleTask) -> None:
        super().__init__(page)
        self.task: ScheduleTask = task
        self.page: ScheduleInterface = page
        layout = QVBoxLayout(self)
        self.next_at: datetime | None = None
        layout.setContentsMargins(20, 16, 18, 16)
        layout.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(10)
        self.enabled_check: CheckBox = CheckBox(self)
        self.enabled_check.setFixedSize(22, 22)
        self.enabled_check.clicked.connect(
            lambda checked: page._invoke(page.controller.set_enabled, self.task.id, checked)
        )
        header.addWidget(self.enabled_check)
        self.name_label: StrongBodyLabel = StrongBodyLabel('', self)
        self.name_label.setWordWrap(True)
        header.addWidget(self.name_label, 1)
        self.buttons: dict[str, QAbstractButton] = {}
        run_button = PushButton(FluentIcon.PLAY, '立即运行', self)
        run_button.clicked.connect(lambda: page._invoke(page.controller.run_now, self.task.id))
        edit_button = TransparentToolButton(FluentIcon.EDIT, self)
        edit_button.setToolTip('编辑计划')
        edit_button.setAccessibleName('编辑计划')
        edit_button.clicked.connect(lambda: page.open_editor(self.task))
        self.more_button: TransparentToolButton = TransparentToolButton(FluentIcon.MORE, self)
        self.more_button.setToolTip('更多操作')
        self.more_button.setAccessibleName('更多操作')
        self.more_button.clicked.connect(self._show_more_menu)
        for button in (run_button, edit_button, self.more_button):
            header.addWidget(button)
        self.buttons.update({'立即运行': run_button, '编辑': edit_button})

        self.more_menu: RoundMenu = RoundMenu(parent=self)
        self.copy_action: Action = Action(FluentIcon.COPY, '复制计划', self.more_menu)
        self.copy_action.triggered.connect(lambda: page.open_editor(self.task, duplicate=True))
        self.delete_action: Action = Action(FluentIcon.DELETE, '删除计划', self.more_menu)
        self.delete_action.triggered.connect(lambda: page.confirm_delete(self.task))
        self.more_menu.addAction(self.copy_action)
        self.more_menu.addSeparator()
        self.more_menu.addAction(self.delete_action)

        self.detail_layout: QBoxLayout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.detail_layout.setSpacing(16)
        self.dial = ScheduleDial(self)
        self.detail_layout.addWidget(self.dial, 0, Qt.AlignmentFlag.AlignVCenter)
        time_layout = QVBoxLayout()
        time_layout.setSpacing(2)
        time_layout.addStretch(1)
        self.time_label: TitleLabel = TitleLabel('', self)
        self.repeat_label: CaptionLabel = CaptionLabel('', self)
        self.repeat_label.setWordWrap(True)
        time_layout.addWidget(self.time_label)
        time_layout.addWidget(self.repeat_label)
        time_layout.addStretch(1)
        self.detail_layout.addLayout(time_layout, 1)
        details = QVBoxLayout()
        details.setSpacing(4)
        details.addLayout(header)
        self.summary_label: BodyLabel = BodyLabel('', self)
        self.summary_label.setWordWrap(True)
        details.addWidget(self.summary_label)
        self.next_label: CaptionLabel = CaptionLabel('', self)
        self.next_label.setWordWrap(True)
        details.addWidget(self.next_label)
        self.status_label: CaptionLabel = CaptionLabel('', self)
        self.status_label.setWordWrap(True)
        details.addWidget(self.status_label)
        self.detail_layout.addLayout(details, 5)
        layout.addLayout(self.detail_layout)
        cancel_button = PushButton('取消排队', self)
        cancel_button.clicked.connect(lambda: page._invoke(page.controller.cancel_pending, self.task.id))
        layout.addWidget(cancel_button, alignment=Qt.AlignmentFlag.AlignRight)
        self.buttons['取消排队'] = cancel_button
        self.search_text: str = ''
        for label in (self.name_label, self.summary_label, self.status_label, self.repeat_label, self.next_label):
            label.setTextFormat(Qt.TextFormat.PlainText)
        apply_control_skin(self)
        font = self.name_label.font()
        font.setPointSizeF(13)
        self.name_label.setFont(font)

    def _show_more_menu(self) -> None:
        self.more_menu.exec(self.more_button.mapToGlobal(self.more_button.rect().bottomLeft()))

    def refresh_state(self, names: dict[int, str], targets: dict[str, str], now: datetime) -> None:
        """读取当前计划与账号名称，所有回调也使用最新计划对象。"""
        task = self.task
        account = names.get(task.instance_idx, f'账号已删除（{task.instance_idx}）')
        target = targets.get(task.app_id, f'目标不可用（{task.app_id}）')
        period = {'daily': '每天', 'weekly': '、'.join(WEEKDAYS[day - 1] for day in task.weekdays),
                  'once': task.date or ''}[task.repeat]
        self.name_label.setText(task.name)
        self.enabled_check.setChecked(task.enabled)
        self.enabled_check.setToolTip('停用计划' if task.enabled else '启用计划')
        self.enabled_check.setAccessibleName(f'启用计划：{task.name}')
        self.dial.display(task.time, task.enabled)
        self.time_label.setText(task.time)
        self.repeat_label.setText(period)
        self.summary_label.setText(f'{account}  ·  {target}')
        self.search_text = f'{task.name} {account} {target} {task.app_id} {task.id} {task.time} {period}'.casefold()
        self.next_at = self.page.controller.service.next_run(task, now)
        next_text = '已停用' if not task.enabled else '无后续时间'
        if self.next_at:
            next_text = f'下次 {self.page.relative_time(self.next_at, now)}'
        self.next_label.setText(f'{next_text}  ·  忙碌时{"排队" if task.busy_policy == "queue" else "跳过"}')
        status = STATUS_TEXT.get(task.last_status, task.last_status or '尚未运行')
        self.status_label.setText(
            f'{status}  ·  {task.last_message}' if task.last_message else status
        )
        self.status_label.setVisible(bool(task.last_status or task.last_message))
        tone = {'completed': 'success', 'success': 'success', 'failed': 'error', 'partial': 'gold',
                'interrupted': 'error', 'running': 'violet', 'queued': 'violet'}.get(task.last_status, 'muted')
        self.status_label.setTextColor(getattr(LIGHT_PALETTE, tone), getattr(DARK_PALETTE, tone))
        tone = 'violet' if self.next_at else 'muted'
        self.time_label.setTextColor(getattr(LIGHT_PALETTE, tone), getattr(DARK_PALETTE, tone))
        self.buttons['取消排队'].setVisible(task.last_status == 'queued')
        self.buttons['取消排队'].setEnabled(task.last_status == 'queued')
        self.buttons['立即运行'].setEnabled(
            getattr(self.page.ctx, 'ready_for_application', True)
            and task.id != self.page.controller.service.running_task_id and task.last_status != 'queued'
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.dial.setVisible(self.width() >= 730)
        self.detail_layout.setDirection(
            QBoxLayout.Direction.TopToBottom if self.width() < 540 else QBoxLayout.Direction.LeftToRight
        )


class ScheduleInterface(BaseInterface):
    """全局定时计划管理；不持有第二套运行或配置状态。"""

    def __init__(self, ctx: ZContext, controller: Any, parent: QWidget | None = None) -> None:
        super().__init__('schedule_interface', '定时计划', FluentIcon.CALENDAR, parent)
        self.ctx: ZContext = ctx
        self.controller: Any = controller
        self.cards: list[ScheduleTaskCard] = []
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
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(16)
        heading = RemiellePageHeader('定时计划', content)
        self.new_button: PrimaryPushButton = PrimaryPushButton('新建计划', content, FluentIcon.ADD)
        apply_primary_skin(self.new_button)
        self.new_button.clicked.connect(lambda: self.open_editor())
        heading.add_action(self.new_button)
        layout.addWidget(heading)
        self.upcoming = BodyLabel('', content)
        self.upcoming.setTextFormat(Qt.TextFormat.PlainText)
        self.upcoming.setWordWrap(True)
        self.upcoming.setAccessibleName('筛选结果中最早的执行计划')
        layout.addWidget(self.upcoming)
        filters = QHBoxLayout()
        self.search: SearchLineEdit = SearchLineEdit(content)
        self.search.setPlaceholderText('搜索计划、账号、任务或时间')
        self.search.setAccessibleName('搜索定时计划')
        filters.addWidget(self.search, 1)
        self.category: ComboBox = ComboBox(content)
        self.category.addItems(['全部计划', '已启用', '已停用', '当前账号', '需要处理'])
        self.category.setAccessibleName('筛选定时计划')
        filters.addWidget(self.category)
        self.by_time = TransparentTogglePushButton(FluentIcon.DATE_TIME, '按时间', content)
        self.by_time.setAccessibleName('按下次执行时间排序')
        self.by_time.setToolTip('按下次执行时间排序，不改变实际排队顺序')
        self.by_time.toggled.connect(self._filter_cards)
        filters.addWidget(self.by_time)
        layout.addLayout(filters)
        self.run_controls: QWidget = QWidget(content)
        toolbar = FlowLayout(self.run_controls, needAni=False)
        toolbar.setContentsMargins(0, 0, 0, 0)
        self.pause_button: PushButton = PushButton(FluentIcon.PAUSE, '暂停', content)
        self.stop_button: PushButton = PushButton(FluentIcon.CLOSE, '停止全部', content)
        self.cancel_button: PushButton = PushButton('取消全部排队', content)
        self.reload_button: TransparentToolButton = TransparentToolButton(FluentIcon.SYNC, content)
        self.reload_button.setToolTip('重新加载计划')
        self.reload_button.setAccessibleName('重新加载计划')
        self.reload_button.clicked.connect(lambda: self._invoke(controller.reload))
        self.pause_button.setToolTip('暂停或继续当前正在运行的任务')
        self.stop_button.setToolTip('停止当前任务并取消所有等待中的计划')
        for button, callback in ((self.pause_button, controller.toggle_pause), (self.stop_button, controller.stop_all),
                                 (self.cancel_button, controller.cancel_pending)):
            button.clicked.connect(lambda _checked=False, action=callback: self._invoke(action))
            toolbar.addWidget(button)
        status_row = QHBoxLayout()
        self.count_label: CaptionLabel = CaptionLabel('', content)
        status_row.addWidget(self.count_label, 1)
        self.running_label: CaptionLabel = CaptionLabel('', content)
        status_row.addWidget(self.running_label)
        status_row.addWidget(self.reload_button)
        layout.addLayout(status_row)
        layout.addWidget(self.run_controls)
        self.error_label: BodyLabel = BodyLabel('', content)
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)
        self.empty_label: BodyLabel = BodyLabel('还没有定时计划。点击“新建计划”选择账号和运行时间。', content)
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_label)
        self.empty_action: PushButton = PushButton('创建第一个计划', content)
        self.empty_action.clicked.connect(self._on_empty_action)
        layout.addWidget(self.empty_action, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.cards_layout: QVBoxLayout = QVBoxLayout()
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(12)
        layout.addLayout(self.cards_layout)
        explanation = CaptionLabel('使用电脑本地时间。助手退出或电脑休眠期间错过的计划不会补跑。', content)
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        self.timer: QTimer = QTimer(self)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(self.refresh)
        controller.changed.connect(self.refresh)
        controller.error.connect(self._show_error)
        self.search.textChanged.connect(self._filter_cards)
        self.category.currentIndexChanged.connect(self._filter_cards)
        apply_control_skin(content)
        self.upcoming.setTextColor(LIGHT_PALETTE.rose, DARK_PALETTE.rose)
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
        names = {item.idx: item.name for item in self.ctx.one_dragon_config.instance_list}
        miyoushe = getattr(getattr(self.window(), 'chat_controller', None), 'miyoushe', None)
        if miyoushe is not None and miyoushe.account in names:
            nickname = (miyoushe.snapshot.get('selected_role') or {}).get('nickname')
            if nickname:
                names[miyoushe.account] = nickname
        targets = available_targets(self.ctx)
        now = datetime.now()
        self.new_button.setEnabled(getattr(self.ctx, 'ready_for_application', True))
        existing = {card.task.id: card for card in self.cards}
        cards = []
        for task in tasks:
            card = existing.pop(task.id, None)
            if card is None:
                card = ScheduleTaskCard(self, task)
            card.task = task
            card.refresh_state(names, targets, now)
            cards.append(card)
        for card in existing.values():
            self.cards_layout.removeWidget(card)
            card.more_menu.close()
            card.hide()
            card.deleteLater()
        self.cards = cards
        self._filter_cards()
        run = self.ctx.run_context
        pending = self.controller.service.pending_count
        self.running_label.setText(f'{run.run_status_text}  ·  排队 {pending} 项' if pending else run.run_status_text)
        self.pause_button.setText('继续' if run.is_context_pause else '暂停')
        self.pause_button.setIcon(FluentIcon.PLAY if run.is_context_pause else FluentIcon.PAUSE)
        self.pause_button.setEnabled(run.is_context_running or run.is_context_pause)
        self.stop_button.setEnabled(run.is_busy or bool(self.controller.service.pending_count))
        self.cancel_button.setEnabled(bool(self.controller.service.pending_count))
        self.pause_button.setVisible(self.pause_button.isEnabled())
        self.stop_button.setVisible(self.stop_button.isEnabled())
        self.cancel_button.setVisible(self.cancel_button.isEnabled())
        self.run_controls.setVisible(self.stop_button.isEnabled() or self.pause_button.isEnabled())
        if self.controller.error_message:
            self._show_error(self.controller.error_message)

    @staticmethod
    def relative_time(moment: datetime, now: datetime) -> str:
        days = (moment.date() - now.date()).days
        day = {0: '今天', 1: '明天', 2: '后天'}.get(days, moment.strftime('%m-%d'))
        return f'{day} {moment:%H:%M}'

    def _filter_cards(self, *_args: object) -> None:
        query = self.search.text().strip().casefold()
        category = self.category.currentIndex()
        count = 0
        active = self.ctx.one_dragon_config.current_active_instance
        next_card = None
        ordered = sorted(self.cards, key=lambda row: row.next_at or datetime.max) if self.by_time.isChecked() else self.cards
        for index, card in enumerate(ordered):
            if self.cards_layout.indexOf(card) != index:
                self.cards_layout.insertWidget(index, card)
            matches = (True, card.task.enabled, not card.task.enabled,
                       card.task.instance_idx == getattr(active, 'idx', None),
                       card.task.last_status in {'failed', 'interrupted', 'partial', 'expired', 'skipped'})
            visible = (not query or query in card.search_text) and matches[category]
            card.setVisible(visible)
            count += int(visible)
            if visible and card.next_at and (next_card is None or card.next_at < next_card.next_at):
                next_card = card
        self.upcoming.setVisible(next_card is not None)
        self.upcoming.setText(f'{"筛选内下次执行" if category or query else "下次执行"}    '
                              f'{self.relative_time(next_card.next_at, datetime.now())}   ·   {next_card.task.name}'
                              if next_card else '')
        self.count_label.setText(
            f'{len(self.cards)} 项计划 · {sum(card.task.enabled for card in self.cards)} 项启用'
            if count == len(self.cards) else f'显示 {count} / {len(self.cards)} 项计划'
        )
        self.empty_label.setText(
            '没有匹配的计划，试试其他关键词或清除筛选。' if self.cards
            else '还没有定时计划，选择账号和时间，让助手按时开始。'
        )
        self.empty_label.setVisible(count == 0)
        self.empty_action.setText('清除筛选' if self.cards else '创建第一个计划')
        self.empty_action.setVisible(count == 0)
        self.empty_action.setEnabled(bool(self.cards) or self.new_button.isEnabled())

    def _on_empty_action(self) -> None:
        if not self.cards:
            self.open_editor()
            return
        self.search.clear()
        self.category.setCurrentIndex(0)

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
