"""基于真实计划与运行快照的只读明细。"""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QListWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, FluentIcon, ListWidget, SubtitleLabel

from one_dragon.base.operation.application.application_run_state import TaskOutcome
from one_dragon.utils.log_utils import log

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext

_STATES = {
    'running': ('执行中', FluentIcon.PLAY),
    'succeeded': ('完成', FluentIcon.ACCEPT),
    'failed': ('失败', FluentIcon.CLOSE),
    'stopped': ('已停止', FluentIcon.PAUSE),
    'blocked': ('受阻', FluentIcon.INFO),
    'skipped': ('跳过', FluentIcon.REMOVE),
}


class RunTaskView(QWidget):
    """空闲时展示当前账号的启用顺序，执行中与结束后只列实际记录。"""

    def __init__(self, ctx: ZContext, parent: QWidget) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._previous: tuple | None = None
        self._plan: tuple[str, ...] | None = None
        self._account: int | None = None
        self._empty_reason: str = ''
        self.title = SubtitleLabel('任务顺序', self)
        self.title.setFixedHeight(34)
        self.items = ListWidget(self)
        self.items.setIconSize(QSize(16, 16))
        self.items.setAccessibleName('任务执行明细')
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.detail = CaptionLabel('', self)
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.items.currentItemChanged.connect(self._show_detail)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.items, 100)
        layout.addWidget(self.detail)
        layout.addStretch(1)
        self.setMinimumWidth(230)
        self.setMaximumWidth(340)

    def invalidate(self) -> None:
        self._plan = None
        self._previous = None

    @property
    def plan_summary(self) -> str:
        if self._plan:
            return f'当前账号已启用 {len(self._plan)} 项任务'
        return self._empty_reason or '正在读取任务…'

    def _show_detail(self) -> None:
        current = self.items.currentItem()
        message = current.data(Qt.ItemDataRole.UserRole) if current else ''
        self.detail.setText(message or '')
        self.detail.setVisible(bool(message))

    def _load_plan(self) -> str:
        try:
            group = self.ctx.app_group_manager.get_one_dragon_group_config(self.ctx.current_instance_idx)
            self._plan = tuple(item.app_name or item.app_id for item in group.app_list if item.enabled)
        except (OSError, ValueError, KeyError, TypeError):
            log.exception('读取当前账号任务顺序失败')
            self._plan = ()
            return '任务配置读取失败，请检查配置。'
        return '在「任务」中启用要运行的项目。'

    def refresh(self, live: tuple[TaskOutcome, ...]) -> None:
        account = self.ctx.current_instance_idx
        if account != self._account:
            self._account = account
            self.invalidate()
        run = self.ctx.run_context
        ready = self.ctx.ready_for_application
        busy = run.is_busy
        result = run.last_run_result if not busy else None
        tasks = live if busy else getattr(result, 'task_results', ())
        tasks = tuple(task for task in tasks if task.state != 'disabled')
        if not busy and not any(task.instance_idx == account for task in tasks):
            tasks = ()
        key = ready, busy, tasks
        if self._previous == key:
            return
        self._previous = key
        if busy:
            self._plan = None
        self.title.setText('本次运行' if busy else '上次运行' if tasks else '任务顺序')
        rows: list[tuple[str, FluentIcon | None, str]] = []
        empty = '正在读取任务…' if not ready else '等待任务开始'
        if not busy and ready and not tasks:
            if self._plan is None:
                self._empty_reason = self._load_plan()
            empty = self._empty_reason
            for number, name in enumerate(self._plan or (), 1):
                rows.append((f'{number:02d}     {name}', None, ''))
        multiple = len({task.instance_idx for task in tasks}) > 1
        accounts = {item.idx: item.name for item in getattr(self.ctx.one_dragon_config, 'instance_list', ())}
        for task in tasks:
            name = run.get_application_name(task.app_id) if run.is_app_registered(task.app_id) else task.app_id
            state, icon = _STATES.get(task.state, ('未知', FluentIcon.INFO))
            owner = accounts.get(task.instance_idx)
            if multiple:
                alias = owner if owner and not owner.isdecimal() else f'账号 {task.instance_idx}'
                name = f'{alias} · {name}'
            rows.append((f'{state}    {name}', icon, task.status))

        previous = self.items.currentRow() if self.items.hasFocus() else -1
        self.items.clear()
        self.items.setVisible(bool(rows))
        self.detail.setText('' if rows else empty)
        self.detail.setVisible(not rows)
        for title, icon, detail in rows:
            item = QListWidgetItem(title)
            if icon:
                item.setIcon(icon.qicon())
            item.setSizeHint(QSize(0, 44))
            item.setData(Qt.ItemDataRole.UserRole, detail)
            item.setToolTip(title)
            self.items.addItem(item)
        if rows:
            # Fluent 委托在 sizeHint 之外还会为选中描边保留上下间距。
            self.items.setMaximumHeight(sum(self.items.sizeHintForRow(i) for i in range(len(rows))) + 8)
        if tasks:
            index = previous if 0 <= previous < len(tasks) else len(tasks) - 1
            self.items.setCurrentRow(index)
            self.items.scrollToItem(self.items.item(index))
