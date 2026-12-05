"""原生组件共用标题、来源与状态通知，不持有 Controller 或业务工具。"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from zzz_od.ai.generative_ui.state import validate_state
from zzz_od.gui.generative_ui.theme import SemanticButton, plain_label
from zzz_od.gui.widgets.remielle_theme import skin_palette


class ComponentWidget(QWidget):
    """对外只发送状态与明确表单提交，不能访问游戏或网络。"""

    state_changed = Signal(str, object)
    form_submitted = Signal(str, object, bool)

    def __init__(self, data: dict[str, Any], state: dict[str, Any], parent: QWidget | None) -> None:
        super().__init__(parent)
        font = self.font()
        font.setPointSizeF(13)
        self.setFont(font)
        self.data: dict[str, Any] = deepcopy(data)
        self.state: dict[str, Any] = validate_state(data, state)
        self._syncing: bool = False
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setAccessibleName(data['title'])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 12, 0, 12)
        outer.setSpacing(12)
        outer.setAlignment(Qt.AlignmentFlag.AlignTop)
        header = QHBoxLayout()
        self.title: QLabel = plain_label(data['title'], self)
        font = self.title.font()
        font.setBold(True)
        font.setPointSizeF(13)
        self.title.setFont(font)
        header.addWidget(self.title, 1)
        self.collapse_button: QPushButton = QPushButton('收起', self)
        self.collapse_button.setFlat(True)
        self.collapse_button.setMinimumHeight(28)
        self.collapse_button.setAccessibleName(f'展开或收起{data["title"]}')
        self.collapse_button.clicked.connect(self._toggle_collapsed)
        header.addWidget(self.collapse_button)
        outer.addLayout(header)
        self.content: QWidget = QWidget(self)
        self.flow: QVBoxLayout = QVBoxLayout(self.content)
        self.flow.setContentsMargins(0, 0, 0, 0)
        self.flow.setSpacing(12)
        self.flow.setAlignment(Qt.AlignmentFlag.AlignTop)
        outer.addWidget(self.content)
        self._sync_collapsed()
        if data.get('description'):
            self.flow.addWidget(plain_label(data['description'], self, secondary=True))
        source = data.get('source')
        if source:
            prefix = {'example': '示例数据', 'assumption': '估算假设', 'user': '用户提供（模型整理）', 'tool': '查询快照', 'web': '网络资料（模型整理）'}[source['kind']]
            details = f'{prefix} · {source["label"]} · {source["scope"]}'
            if source.get('updated_at'):
                details += f' · {source["updated_at"]}'
            self.flow.addWidget(plain_label(details, self, secondary=True))

    def set_state(self, state: dict[str, Any]) -> None:
        updated = validate_state(self.data, state)
        if updated == self.state:
            return
        self.state = updated
        self._syncing = True
        blockers = [QSignalBlocker(widget) for widget in self.findChildren(QWidget)]
        try:
            self._sync_collapsed()
            self.sync_state()
        finally:
            del blockers
            self._syncing = False

    def commit(self, state: dict[str, Any]) -> None:
        if self._syncing:
            return
        if 'collapsed' in self.state:
            state = {'collapsed': self.state['collapsed'], **state}
        self.state = validate_state(self.data, state)
        self._sync_collapsed()
        self.state_changed.emit(self.data['component_id'], deepcopy(self.state))

    def _toggle_collapsed(self) -> None:
        self.commit({**self.state, 'collapsed': not self.state.get('collapsed', False)})

    def _sync_collapsed(self) -> None:
        collapsed = self.state.get('collapsed', False)
        self.content.setVisible(not collapsed)
        self.collapse_button.setText('展开' if collapsed else '收起')

    def sync_state(self) -> None:
        """子组件把状态快照应用到控件，恢复时不发送用户事件。"""

    def set_active_form(self, request_id: str | None) -> None:
        """非表单无等待状态；统一接口便于渲染器更新。"""

    def apply_theme(self) -> None:
        palette = skin_palette()
        for label in self.findChildren(QLabel):
            label.setStyleSheet(f'color: {palette.muted if label.property("secondary") else palette.text}; background: transparent;')
        for button in self.findChildren(SemanticButton):
            button.apply_theme()
        self.collapse_button.setStyleSheet(f'QPushButton {{ color: {palette.muted}; background: transparent; border: none; padding: 4px; }} QPushButton:focus {{ border: 1px solid {palette.violet}; }}')
