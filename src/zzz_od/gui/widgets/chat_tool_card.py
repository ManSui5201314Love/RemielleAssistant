"""按发生顺序展示工具调用，保留公开前言与真实结果。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from zzz_od.gui.widgets.remielle_theme import skin_palette

STATE_LABELS: dict[str, str] = {
    'running': '进行中', 'waiting': '等你决定', 'complete': '已返回', 'failed': '失败',
    'declined': '未执行', 'skipped': '已跳过', 'cancelled': '已取消', 'accepted': '已受理，尚未完成',
}


class ChatToolCard(QWidget):
    """每次调用可单独展开，更新状态不折叠用户正在阅读的结果。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._steps: list[dict[str, str]] = []
        self.rows: dict[str, tuple[QWidget, QLabel, QPushButton, QLabel]] = {}
        self.flow: QVBoxLayout = QVBoxLayout(self)
        self.flow.setContentsMargins(0, 0, 0, 0)
        self.flow.setSpacing(8)
        self.hide()

    def set_steps(self, steps: list[dict[str, str]]) -> None:
        if steps == self._steps:
            return
        self._steps = [dict(step) for step in steps]
        active = {step['id'] for step in steps}
        for step_id in list(self.rows):
            if step_id not in active:
                row = self.rows.pop(step_id)[0]
                self.flow.removeWidget(row)
                row.deleteLater()
        for step in steps:
            if step['id'] not in self.rows:
                row = QWidget(self)
                layout = QVBoxLayout(row)
                layout.setContentsMargins(0, 0, 0, 0)
                layout.setSpacing(6)
                preface = QLabel(row)
                preface.setTextFormat(Qt.TextFormat.PlainText)
                preface.setWordWrap(True)
                preface.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                preface.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                layout.addWidget(preface)
                toggle = QPushButton(row)
                toggle.setCheckable(True)
                toggle.setCursor(Qt.CursorShape.PointingHandCursor)
                toggle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                toggle.setFixedHeight(32)
                layout.addWidget(toggle)
                detail = QLabel(row)
                detail.setWordWrap(True)
                detail.setTextFormat(Qt.TextFormat.PlainText)
                detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                detail.hide()
                toggle.toggled.connect(detail.setVisible)
                layout.addWidget(detail)
                self.flow.addWidget(row)
                self.rows[step['id']] = row, preface, toggle, detail
            _, preface, toggle, detail = self.rows[step['id']]
            preface.setText(step.get('commentary', ''))
            preface.setVisible(bool(step.get('commentary')))
            toggle.setText(f"{step['title']}  ·  {STATE_LABELS[step['state']]}  ›")
            toggle.setToolTip(f"{step['title']}：{STATE_LABELS[step['state']]}")
            detail.setText(step['detail'] or '正在等待工具返回结果。')
        self.setVisible(bool(steps))
        self.apply_theme()

    def apply_theme(self) -> None:
        palette = skin_palette()
        self.setStyleSheet(f'QPushButton {{ background: {palette.panel_top}; color: {palette.muted}; '
                           f'border: 1px solid {palette.edge}; border-radius: 8px; '
                           'text-align: left; padding: 2px 10px; font-size: 10.5pt; } '
                           f'QPushButton:hover {{ color: {palette.violet}; border-color: {palette.violet}; }} '
                           f'QPushButton:checked {{ background: {palette.hover}; }} '
                           f'QPushButton:focus {{ border: 2px solid {palette.violet}; }} '
                           f'QLabel {{ color: {palette.muted}; background: transparent; font-size: 10.5pt; }}')
        for _, preface, _, _ in self.rows.values():
            preface.setStyleSheet(f'color: {palette.text}; font-size: 13pt; background: transparent; padding: 4px 0 10px;')
