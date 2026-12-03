"""本地运行报告查看器，沿用执行上下文的数据，不解析日志。"""
from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import (
    CaptionLabel,
    ComboBox,
    MessageBoxBase,
    PushButton,
    SubtitleLabel,
    TextEdit,
)

from one_dragon.base.operation.application.execution_history import ExecutionHistory


class ExecutionReportDialog(MessageBoxBase):
    def __init__(self, history: ExecutionHistory, parent: QWidget) -> None:
        """展示同一份共享报告，并提供原文件保护下的刷新与重试。"""
        super().__init__(parent)
        self.history: ExecutionHistory = history
        self.reports: list[dict[str, Any]] = []
        self.viewLayout.addWidget(SubtitleLabel('本地运行报告', self))
        self.selector = ComboBox(self)
        self.viewLayout.addWidget(self.selector)
        self.refresh_button = PushButton('刷新 / 重试保存', self)
        self.viewLayout.addWidget(self.refresh_button)
        self.status_label = CaptionLabel(self)
        self.status_label.setWordWrap(True)
        self.viewLayout.addWidget(self.status_label)
        self.content = TextEdit(self)
        self.content.setReadOnly(True)
        self.content.setMinimumSize(600, 360)
        self.viewLayout.addWidget(self.content)
        self.selector.currentIndexChanged.connect(self._show_report)
        self.yesButton.setText('复制报告')
        self.cancelButton.setText('关闭')
        self.yesButton.clicked.connect(lambda: QApplication.clipboard().setText(self.content.toPlainText()))
        self.refresh_button.clicked.connect(self._refresh_reports)
        self._refresh_reports()

    def _refresh_reports(self) -> None:
        """重试 I/O 后保留原选择；有错误时继续展示最后已知结果。"""
        index = self.selector.currentIndex()
        selected = self.reports[index]['id'] if 0 <= index < len(self.reports) else None
        self.refresh_button.setEnabled(False)
        blocked = self.selector.blockSignals(True)
        try:
            self.reports = self.history.snapshot()
            self.selector.clear()
            states = {'completed': '完成', 'failed': '失败', 'stopped': '停止', 'interrupted': '意外中断', 'not_started': '未启动', 'running': '运行中'}
            selected_index = 0
            for index, report in enumerate(self.reports):
                self.selector.addItem(f'{report["started_at"]} · 账号 {report["instance_idx"]} · {states.get(report["state"], report["state"])}')
                if report['id'] == selected:
                    selected_index = index
            self.selector.setCurrentIndex(selected_index if self.reports else -1)
            self._show_report(selected_index)
            if self.history.error:
                self.status_label.setText(f'{self.history.error}\n请检查磁盘空间、文件占用或修复文件后重试。路径：{self.history.path}')
                if not self.reports:
                    self.content.setPlainText(self.history.error)
            else:
                self.status_label.setText('已刷新本地报告；意外退出只记录中断，不自动续跑。')
                if not self.reports:
                    self.content.setPlainText('暂无运行报告。后续执行结果会保存在本机，最多保留 30 轮。\n意外退出只记录中断，不自动续跑。')
        finally:
            self.selector.blockSignals(blocked)
            self.refresh_button.setEnabled(True)

    def _show_report(self, index: int) -> None:
        """切换报告正文，错误提示始终独立保留。"""
        if not 0 <= index < len(self.reports):
            return
        report = self.reports[index]
        states = {'running': '运行中', 'succeeded': '完成', 'failed': '失败', 'blocked': '未执行', 'disabled': '未启用', 'skipped': '跳过', 'stopped': '停止', 'interrupted': '意外中断'}
        lines = [f'入口：{report["app_id"]} · 账号 {report["instance_idx"]}', f'开始：{report["started_at"]}', f'结束：{report.get("finished_at") or "尚未结束"}', f'结果：{report.get("status") or "—"}', '']
        for task in report['tasks']:
            lines.append(f'账号 {task["instance_idx"]} · {task["app_id"]} · {states.get(task["state"], task["state"])}\n{task.get("status") or "—"}\n')
        self.content.setPlainText('\n'.join(lines))
