"""本地运行报告查看器，沿用执行上下文的数据，不解析日志。"""
from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import ComboBox, MessageBoxBase, SubtitleLabel, TextEdit

from one_dragon.base.operation.application.execution_history import ExecutionHistory


class ExecutionReportDialog(MessageBoxBase):
    def __init__(self, history: ExecutionHistory, parent: QWidget) -> None:
        super().__init__(parent)
        self.reports: list[dict[str, Any]] = history.snapshot()
        self.viewLayout.addWidget(SubtitleLabel('本地运行报告', self))
        self.selector = ComboBox(self)
        states = {'completed': '完成', 'failed': '失败', 'stopped': '停止', 'interrupted': '意外中断', 'not_started': '未启动', 'running': '运行中'}
        for report in self.reports:
            self.selector.addItem(f'{report["started_at"]} · 账号 {report["instance_idx"]} · {states.get(report["state"], report["state"])}')
        self.viewLayout.addWidget(self.selector)
        self.content = TextEdit(self)
        self.content.setReadOnly(True)
        self.content.setMinimumSize(600, 360)
        self.viewLayout.addWidget(self.content)
        self.selector.currentIndexChanged.connect(self._show_report)
        self.yesButton.setText('复制报告')
        self.cancelButton.setText('关闭')
        self.yesButton.clicked.connect(lambda: QApplication.clipboard().setText(self.content.toPlainText()))
        self._show_report(0)
        if history.error:
            self.content.setPlainText(history.error)
        elif not self.reports:
            self.content.setPlainText('暂无运行报告。后续执行结果会保存在本机，最多保留 30 轮。\n意外退出只记录中断，不自动续跑。')

    def _show_report(self, index: int) -> None:
        if not 0 <= index < len(self.reports):
            return
        report = self.reports[index]
        states = {'running': '运行中', 'succeeded': '完成', 'failed': '失败', 'blocked': '未执行', 'disabled': '未启用', 'skipped': '跳过', 'stopped': '停止', 'interrupted': '意外中断'}
        lines = [f'入口：{report["app_id"]} · 账号 {report["instance_idx"]}', f'开始：{report["started_at"]}', f'结束：{report.get("finished_at") or "尚未结束"}', f'结果：{report.get("status") or "—"}', '']
        for task in report['tasks']:
            lines.append(f'账号 {task["instance_idx"]} · {task["app_id"]} · {states.get(task["state"], task["state"])}\n{task.get("status") or "—"}\n')
        self.content.setPlainText('\n'.join(lines))
