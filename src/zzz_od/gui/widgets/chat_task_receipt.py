"""主聊天与桌宠共用的运行回执。展开、筛选与复制只作用于本地。"""
from __future__ import annotations

from collections import Counter
from typing import Any

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import FluentIcon, TransparentToolButton

from zzz_od.ai.task_receipt import (
    ACTIVE,
    PHASES,
    STATES,
    TASK_STATES,
    receipt_text,
)
from zzz_od.gui.generative_ui.theme import SemanticButton, plain_label, semantic_color
from zzz_od.gui.services.execution_report_presenter import task_needs_attention
from zzz_od.gui.widgets.remielle_theme import skin_palette
from zzz_od.gui.widgets.task_result_strip import TASK_TONES, TaskResultStrip


def _color(state: str) -> str:
    return semantic_color(TASK_TONES.get(state, 'neutral')).name()


def _needs_attention(row: dict[str, str]) -> bool:
    return task_needs_attention(row['state'], row['status'])


class _TaskLine(QWidget):
    """名称与状态保持同一行，原因在下一行随窗口宽度换行。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.state: str = ''
        column = QVBoxLayout(self)
        column.setContentsMargins(27, 4, 0, 4)
        column.setSpacing(3)
        heading = QHBoxLayout()
        self.title: QLabel = plain_label('', self)
        self.status: QLabel = QLabel(self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        heading.addWidget(self.title, 1)
        heading.addWidget(self.status)
        column.addLayout(heading)
        self.reason: QLabel = plain_label('', self, secondary=True)
        self.reason.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(self.reason)
        self.settings_button: QPushButton | None = None
        self.retry_button: QPushButton | None = None

    def set_actions(self, receipt: ChatTaskReceipt, index: int, visible: bool) -> None:
        """仅为待处理行创建按钮，筛选隐藏行也保留原始序号。"""
        if visible and self.settings_button is None:
            request_id = receipt.data['request_id']
            actions = QHBoxLayout()
            actions.setSpacing(8)
            self.settings_button = QPushButton('去配置', self)
            self.retry_button = QPushButton('重试这一项', self)
            for button, action in ((self.settings_button, 'open_task_settings'), (self.retry_button, 'retry_task_item')):
                button.setMinimumHeight(31)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setAccessibleName(f'{self.title.text()} · {button.text()}')
                button.clicked.connect(lambda checked=False, name=action: receipt.action_requested.emit(request_id, index, name))
                actions.addWidget(button)
            actions.addStretch()
            self.layout().addLayout(actions)
            self.apply_theme()
        for button in (self.settings_button, self.retry_button):
            if button is not None:
                button.setVisible(visible)
                button.setEnabled(receipt.actions_enabled)

    def assign(self, row: dict[str, str]) -> None:
        self.state = row['state']
        self.title.setText(row['name'])
        self.status.setText(TASK_STATES[self.state])
        self.reason.setText(row['status'])
        self.reason.setVisible(bool(row['status']))
        self.apply_theme()

    def apply_theme(self) -> None:
        palette = skin_palette()
        self.title.setStyleSheet(f'color: {palette.text}; background: transparent; font-size: 11.5pt;')
        self.reason.setStyleSheet(f'color: {palette.muted}; background: transparent;')
        self.status.setStyleSheet(f'color: {_color(self.state)}; background: transparent; font-size: 10.5pt;')
        for button, bg, fg in ((self.settings_button, palette.hover, palette.text),
                               (self.retry_button, palette.selected, palette.violet)):
            if button is not None:
                button.setStyleSheet(
                    f'QPushButton {{ background: {bg}; color: {fg}; font-size: 10.5pt; padding: 3px 12px; '
                    'border: 1px solid transparent; border-radius: 7px; }'
                    f'QPushButton:hover, QPushButton:focus {{ border-color: {palette.violet}; }}'
                    f'QPushButton:disabled {{ color: {palette.muted}; background: {palette.hover}; }}')
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        """用形状区分完成、失败、跳过和运行，避免只靠颜色辨认。"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(10, 4 + self.title.fontMetrics().height() / 2)
        color = semantic_color(TASK_TONES.get(self.state, 'neutral'))
        tint = color.lighter(100)
        tint.setAlpha(36)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(tint)
        painter.drawEllipse(QPointF(), 9, 9)
        painter.setPen(QPen(color, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if self.state == 'succeeded':
            painter.drawLine(-4, 0, -1, 3)
            painter.drawLine(-1, 3, 4, -3)
        elif self.state in {'failed', 'interrupted', 'blocked'}:
            painter.drawLine(0, -4, 0, 0)
            painter.drawPoint(0, 4)
        elif self.state == 'running':
            painter.drawLine(0, -4, 0, 0)
            painter.drawLine(0, 0, 3, 2)
        else:
            painter.drawLine(-3, 0, 3, 0)


class ChatTaskReceipt(QWidget):
    """一条本机任务记录。只在展开时创建明细，状态变动保留展开与筛选选择。"""

    about_to_resize = Signal()
    action_requested = Signal(str, int, str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.data: dict[str, Any] = {}
        self.actions_enabled = True
        self.rows: list[_TaskLine] = []
        self._rendered: list[dict[str, str]] = []
        self.setMinimumWidth(0)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 3, 0, 3)
        column.setSpacing(9)
        heading = QHBoxLayout()
        heading.setSpacing(10)
        self.title: QLabel = plain_label('', self)
        self.status: QLabel = QLabel(self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.copy_button: TransparentToolButton = TransparentToolButton(FluentIcon.COPY, self)
        self.copy_button.setFixedSize(28, 28)
        self.copy_button.setIconSize(QSize(15, 15))
        self.copy_button.setAccessibleName('复制任务结果')
        self.copy_button.clicked.connect(self._copy)
        heading.addWidget(self.title, 1)
        heading.addWidget(self.status)
        heading.addWidget(self.copy_button)
        column.addLayout(heading)
        self.strip: TaskResultStrip = TaskResultStrip(self)
        column.addWidget(self.strip)
        self.summary: QLabel = plain_label('', self, secondary=True)
        column.addWidget(self.summary)
        self.note: QLabel = plain_label('', self, secondary=True)
        self.note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(self.note)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.toggle: QPushButton = QPushButton('展开明细', self)
        self.toggle.setCheckable(True)
        self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle.setMinimumHeight(32)
        self.toggle.toggled.connect(self._expand)
        actions.addWidget(self.toggle)
        self.attention: SemanticButton = SemanticButton('只看待处理', self, 'warning')
        self.attention.setMinimumHeight(32)
        self.attention.setFixedWidth(132)
        self.attention.layout().setContentsMargins(10, 5, 24, 5)
        font = self.attention.caption.font()
        font.setPointSizeF(10.5)
        self.attention.caption.setFont(font)
        self.attention.toggled.connect(self._filter)
        self.attention.hide()
        actions.addWidget(self.attention)
        actions.addStretch(1)
        column.addLayout(actions)
        self.details: QWidget = QWidget(self)
        self.lines: QVBoxLayout = QVBoxLayout(self.details)
        self.lines.setContentsMargins(0, 0, 0, 0)
        self.lines.setSpacing(6)
        column.addWidget(self.details)
        self.details.hide()
        self.disabled_toggle: QPushButton = QPushButton(self)
        self.disabled_toggle.setCheckable(True)
        self.disabled_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.disabled_toggle.toggled.connect(self._filter)
        self.disabled_toggle.hide()
        column.addWidget(self.disabled_toggle, 0, Qt.AlignmentFlag.AlignLeft)

    def set_receipt(self, receipt: dict[str, Any]) -> None:
        if self.data == receipt:
            return
        if self.data.get('request_id') != receipt['request_id']:
            self.toggle.setChecked(False)
            self.attention.setChecked(False)
            self.disabled_toggle.setChecked(False)
            for row in self.rows:
                self.lines.removeWidget(row)
                row.hide()
                row.deleteLater()
            self.rows.clear()
            self._rendered = []
        self.data = receipt
        self.title.setText(receipt['title'])
        self.status.setText(PHASES.get(receipt['phase'], STATES[receipt['state']]))
        self.copy_button.setToolTip('复制任务结果')
        tasks = receipt['tasks']
        counts = Counter(row['state'] for row in tasks)
        self.strip.states = [row['state'] for row in tasks if row['state'] != 'disabled']
        self.strip.setVisible(len(self.strip.states) > 1)
        parts = [f'{label} {counts[state]} 项' for state, label in TASK_STATES.items() if counts[state]]
        if receipt['total'] > len(tasks):
            parts.append(f'仅显示前 {len(tasks)} 项，完整记录见运行报告')
        if receipt['automatic']:
            parts.append('自动同意')
        self.summary.setText('  ·  '.join(parts))
        self.summary.setVisible(bool(parts))
        self.strip.setAccessibleDescription(self.summary.text())
        self.strip.setToolTip(self.summary.text())
        self.toggle.setVisible(bool(tasks))
        self._sync_rows()
        self.apply_theme()
        self.setAccessibleName(f'{receipt["title"]} · {self.status.text()}')

    def _expand(self, selected: bool) -> None:
        self.about_to_resize.emit()
        self._sync_rows()

    def _sync_rows(self) -> None:
        tasks = self.data.get('tasks', [])
        expanded = self.toggle.isChecked() and bool(tasks)
        self.toggle.setText('收起明细  ∧' if expanded else '展开明细  ∨')
        self.toggle.setAccessibleDescription('已展开' if expanded else '已收起')
        issues = [row for row in tasks if _needs_attention(row)]
        running = next((row for row in tasks if row['state'] == 'running'), None)
        note = self.data.get('status', '')
        if running:
            note = f'当前任务 · {running["name"]}'
        elif issues and not expanded and not (note and self.data['state'] in {'failed', 'stopped', 'interrupted'}):
            first = issues[0]
            note = ' · '.join(filter(None, (first['name'], first['status'] or TASK_STATES[first['state']])))
        elif tasks and expanded and note in {row['status'] for row in tasks}:
            note = ''
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.details.setVisible(expanded)
        self.disabled_toggle.setVisible(False)
        if not issues or len(issues) == len(tasks):
            self.attention.setChecked(False)
        self.attention.setVisible(expanded and 0 < len(issues) < len(tasks))
        if not expanded:
            return
        while len(self.rows) < len(tasks):
            row = _TaskLine(self.details)
            self.lines.addWidget(row)
            self.rows.append(row)
        actionable = bool(self.data['report_id']) and self.data['state'] not in ACTIVE and self.data['state'] != 'unknown'
        for index, row in enumerate(self.rows):
            if index >= len(tasks):
                row.hide()
                continue
            if index >= len(self._rendered) or self._rendered[index] != tasks[index]:
                row.assign(tasks[index])
            row.set_actions(self, index, actionable and _needs_attention(tasks[index]))
        self._rendered = tasks
        self._show_matching()

    def set_actions_enabled(self, enabled: bool) -> None:
        self.actions_enabled = enabled
        for row in self.rows:
            for button in (row.settings_button, row.retry_button):
                if button is not None:
                    button.setEnabled(enabled)

    def _filter(self, selected: bool) -> None:
        self.about_to_resize.emit()
        self._show_matching()

    def _show_matching(self) -> None:
        tasks = self.data.get('tasks', [])
        disabled = sum(row['state'] == 'disabled' for row in tasks)
        focus = self.attention.isChecked()
        all_disabled = disabled == len(tasks)
        self.disabled_toggle.setVisible(self.toggle.isChecked() and 0 < disabled < len(tasks) and not focus)
        self.disabled_toggle.setText('收起未启用项' if self.disabled_toggle.isChecked() else f'查看 {disabled} 项未启用任务')
        for index, row in enumerate(self.rows):
            row.setVisible(index < len(tasks) and (not focus or _needs_attention(tasks[index])) and (
                row.state != 'disabled' or all_disabled or self.disabled_toggle.isChecked()))

    def _copy(self) -> None:
        QApplication.clipboard().setText(receipt_text(self.data))
        self.copy_button.setToolTip('已复制任务结果')

    def apply_theme(self) -> None:
        palette = skin_palette()
        color = _color(self.data.get('state', 'unknown'))
        self.title.setStyleSheet(f'color: {palette.text}; background: transparent; font-size: 13pt; font-weight: 600;')
        self.status.setStyleSheet(f'color: {color}; background: transparent; font-size: 11pt; font-weight: 600;')
        self.summary.setStyleSheet(f'color: {palette.muted}; background: transparent;')
        self.note.setStyleSheet(f'color: {palette.text}; background: transparent; font-size: 11pt;')
        self.toggle.setStyleSheet(
            f'QPushButton {{ border: 1px solid transparent; color: {palette.violet}; padding: 3px 6px; '
            'background: transparent; font-size: 10.5pt; border-radius: 7px; }'
            f'QPushButton:hover {{ background: {palette.hover}; }} '
            f'QPushButton:focus {{ border-color: {palette.violet}; }}')
        self.attention.apply_theme()
        self.disabled_toggle.setStyleSheet(self.toggle.styleSheet())
        self.strip.update()
        for row in self.rows:
            row.apply_theme()
