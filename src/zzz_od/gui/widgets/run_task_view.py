"""基于真实计划与运行快照的只读明细。"""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    FluentIcon,
    ListWidget,
    PushButton,
    SubtitleLabel,
    TransparentTogglePushButton,
)

from one_dragon.base.operation.application.application_run_state import TaskOutcome
from one_dragon.utils.log_utils import log
from zzz_od.gui.services.execution_report_presenter import task_needs_attention
from zzz_od.gui.widgets.task_result_strip import TaskResultStrip

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_run_state import (
        RunMonitorFrame,
    )
    from zzz_od.context.zzz_context import ZContext

_STATES = {
    'running': ('执行中', FluentIcon.PLAY),
    'succeeded': ('完成', FluentIcon.ACCEPT),
    'failed': ('失败', FluentIcon.CLOSE),
    'stopped': ('已停止', FluentIcon.PAUSE),
    'interrupted': ('已中断', FluentIcon.INFO),
    'blocked': ('受阻', FluentIcon.INFO),
    'skipped': ('跳过', FluentIcon.REMOVE),
}
_FILTERS = ('全部', '已完成', '待处理')


def _key(task: TaskOutcome) -> tuple[int, str, str]:
    return task.instance_idx, task.group_id, task.app_id


class RunTaskView(QWidget):
    """空闲时展示启用顺序，执行中与结束后只列当前账号的实际记录。"""

    report_requested = Signal(str, object)

    def __init__(self, ctx: ZContext, parent: QWidget) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._previous: tuple | None = None
        self._run_id: str | None = None
        self._plan: tuple[str, ...] | None = None
        self._account: int | None = None
        self._empty_reason: str = ''
        self._report_id: str | None = None
        self._pinned: tuple[int, str, str] | None = None
        self._groups: tuple[tuple[TaskOutcome, ...], ...] = ((), (), ())
        self.title = SubtitleLabel('任务顺序', self)
        self.title.setFixedHeight(34)
        self.filter_row = QWidget(self)
        row = QHBoxLayout(self.filter_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)
        self.group = QButtonGroup(self)
        self.filters: list[TransparentTogglePushButton] = []
        for index, label in enumerate(_FILTERS):
            button = TransparentTogglePushButton(label, self.filter_row)
            self.group.addButton(button, index)
            row.addWidget(button)
            self.filters.append(button)
        self.group.idClicked.connect(self._filter)
        self.strip = TaskResultStrip(self)
        self.items = ListWidget(self)
        self.items.setIconSize(QSize(16, 16))
        self.items.setAccessibleName('任务执行明细')
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.detail = CaptionLabel('', self)
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.open_task = PushButton('查看本项报告', self, FluentIcon.DOCUMENT)
        self.open_task.clicked.connect(self._open_selected)
        self.items.itemActivated.connect(self._open_selected)
        self.items.currentItemChanged.connect(self._select)
        self.items.itemClicked.connect(self._select)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.strip)
        layout.addWidget(self.filter_row)
        layout.addWidget(self.items, 100)
        layout.addWidget(self.detail)
        layout.addWidget(self.open_task, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        self.setMinimumWidth(264)
        self.setMaximumWidth(356)
        self.reset_account()

    def invalidate(self) -> None:
        self._plan = None
        self._previous = None

    def reset_account(self) -> None:
        """切换账号先清除旧内容，即使此刻收尾线程还在写报告。"""
        self.invalidate()
        self._account = self.ctx.current_instance_idx
        self._run_id = None
        self._empty_reason = ''
        self._report_id = None
        self._groups = ((), (), ())
        self._pinned = None
        self.filters[0].setChecked(True)
        self.title.setText('任务顺序')
        self.strip.states = []
        self.strip.hide()
        self.filter_row.hide()
        self.items.clear()
        self.items.hide()
        self.detail.clear()
        self.open_task.hide()

    @property
    def plan_summary(self) -> str:
        if self._plan:
            return f'当前账号已启用 {len(self._plan)} 项任务'
        return self._empty_reason or '正在读取任务…'

    def _selected(self) -> TaskOutcome | None:
        item = self.items.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _select(self) -> None:
        task = self._selected()
        self._pinned = _key(task) if task else None
        self._show_detail()

    def _show_detail(self, empty: str = '') -> None:
        task = self._selected()
        message = task.status if task else empty
        self.detail.setText(message)
        self.detail.setVisible(bool(message))
        self.open_task.setVisible(bool(task and self._report_id and getattr(self.ctx, 'execution_history', None)))

    def _open_selected(self) -> None:
        task = self._selected()
        if task and self._report_id and self._account == self.ctx.current_instance_idx:
            self.report_requested.emit(self._report_id, task)

    def _load_plan(self) -> str:
        try:
            group = self.ctx.app_group_manager.get_one_dragon_group_config(self.ctx.current_instance_idx)
            self._plan = tuple(item.app_name or item.app_id for item in group.app_list if item.enabled)
        except (OSError, ValueError, KeyError, TypeError):
            log.exception('读取当前账号任务顺序失败')
            self._plan = ()
            return '任务配置读取失败，请检查配置。'
        return '在「任务」中启用要运行的项目。'

    @property
    def issue_count(self) -> int:
        return len(self._groups[2])

    def refresh(self, frame: RunMonitorFrame) -> None:
        if self.ctx.current_instance_idx != self._account:
            self.reset_account()
        ready = self.ctx.ready_for_application
        busy = frame.is_busy
        result = frame.last_run_result
        tasks = frame.tasks if busy else getattr(result, 'task_results', ())
        tasks = tuple(t for t in tasks if t.instance_idx == self._account and t.state != 'disabled')
        report_id = getattr(result, 'report_id', None)
        run_id = frame.run_id or getattr(result, 'run_id', None) or report_id
        key = ready, busy, tasks, report_id, run_id
        if self._previous == key:
            return
        if not tasks or run_id != self._run_id:
            self.filters[0].setChecked(True)
            self._pinned = None
        self._previous = key
        self._run_id = run_id
        self._report_id = report_id
        self.title.setText('本次运行' if busy else '上次运行' if tasks else '任务顺序')
        self.filter_row.setVisible(bool(tasks))
        self.strip.setVisible(len(tasks) > 1)
        self._groups = (tasks, tuple(t for t in tasks if t.state == 'succeeded'),
                        tuple(t for t in tasks if task_needs_attention(t.state, t.status)))
        if busy:
            self._plan = None
        if tasks:
            for button, label, group in zip(self.filters, _FILTERS, self._groups, strict=True):
                button.setText(f'{label} {len(group)}')
                button.setAccessibleName(button.text())
            self.strip.states = [task.state for task in tasks]
            self.strip.setAccessibleDescription('，'.join(button.text() for button in self.filters))
            self.strip.update()
            self._render_tasks()
        else:
            self._show_plan(ready, busy)

    def _show_plan(self, ready: bool, busy: bool) -> None:
        self.items.clear()
        empty = '正在读取任务…' if not ready else '等待任务开始'
        if ready and not busy:
            if self._plan is None:
                self._empty_reason = self._load_plan()
            empty = self._empty_reason
            for number, name in enumerate(self._plan or (), 1):
                item = QListWidgetItem(f'{number:02d}     {name}', self.items)
                item.setSizeHint(QSize(0, 44))
                item.setToolTip(name)
        self._fit_items()
        self._show_detail('' if self.items.count() else empty)

    def _fit_items(self) -> None:
        count = self.items.count()
        self.items.setVisible(bool(count))
        if count:
            self.items.setMaximumHeight(count * self.items.sizeHintForRow(0) + 8)

    def _filter(self, _index: int) -> None:
        self._pinned = None
        self._render_tasks()

    def _render_tasks(self) -> None:
        """只改动变化的行，保留手动选择和滚动位置。"""
        index = self.group.checkedId()
        tasks = self._groups[index]
        run = self.ctx.run_context
        focus = next((i for i, task in enumerate(tasks) if _key(task) == self._pinned), None)
        if focus is None:
            self._pinned = None
            focus = next((i for i, task in enumerate(tasks) if task.state == 'running'), None)
        if focus is None:
            focus = next((i for i, task in enumerate(tasks) if task_needs_attention(task.state, task.status)), 0)
        with QSignalBlocker(self.items):
            while self.items.count() > len(tasks):
                self.items.takeItem(self.items.count() - 1)
            for row, task in enumerate(tasks):
                item = self.items.item(row)
                if item is None:
                    item = QListWidgetItem(self.items)
                    item.setSizeHint(QSize(0, 44))
                if item.data(Qt.ItemDataRole.UserRole) == task:
                    continue
                name = run.get_application_name(task.app_id) if run.is_app_registered(task.app_id) else task.app_id
                state, icon = _STATES.get(task.state, ('未知', FluentIcon.INFO))
                item.setText(f'{state}    {name}')
                item.setIcon(icon.qicon())
                item.setToolTip(' · '.join(filter(None, (name, state, task.status))))
                item.setData(Qt.ItemDataRole.UserRole, task)
            self._fit_items()
            if tasks and self.items.currentRow() != focus:
                self.items.setCurrentRow(focus)
                self.items.scrollToItem(self.items.item(focus))
        self._show_detail(('等待任务开始', '还没有完成的任务', '没有待处理的任务')[index])
