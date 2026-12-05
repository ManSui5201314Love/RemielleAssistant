"""对话行为与 API 凭证分开呈现，弹窗不保存自己的第二份配置。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    PasswordLineEdit,
    PrimaryPushButton,
    PushButton,
    SwitchButton,
    TitleLabel,
)

from zzz_od.gui.widgets.remielle_theme import (
    apply_control_skin,
    apply_primary_skin,
    skin_palette,
)


class ChatSettingsDialog(QDialog):
    """工具授权由用户明确保存，关闭或取消不修改现有行为。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle('对话设置 · 蕾米埃尔')
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumWidth(480)
        self.resize(520, 290)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(18)
        layout.addWidget(TitleLabel('对话设置', self))
        row = QHBoxLayout()
        row.addWidget(BodyLabel('自动同意工具调用', self), 1)
        self.auto_approve_switch: SwitchButton = SwitchButton(self)
        self.auto_approve_switch.setAccessibleName('自动同意工具调用')
        self.auto_approve_switch.setOnText('已开启')
        self.auto_approve_switch.setOffText('已关闭')
        row.addWidget(self.auto_approve_switch)
        layout.addLayout(row)
        scope = CaptionLabel('开启后，蕾米埃尔可直接启动任务、暂停或停止运行、增删定时计划。向你提问时，仍需要你亲自回答。', self)
        scope.setWordWrap(True)
        layout.addWidget(scope)
        self.status: CaptionLabel = CaptionLabel(self)
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.hide()
        layout.addWidget(self.status)
        layout.addStretch()
        footer = QHBoxLayout()
        self.api_button: PushButton = PushButton('API 连接', self)
        footer.addWidget(self.api_button)
        footer.addStretch()
        cancel = PushButton('取消', self)
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.save_button: PrimaryPushButton = PrimaryPushButton('保存', self)
        footer.addWidget(self.save_button)
        layout.addLayout(footer)
        apply_control_skin(self)
        self.apply_theme()

    def apply_theme(self) -> None:
        palette = skin_palette()
        self.setStyleSheet(f'QDialog {{ background: {palette.panel_top}; }}')
        self.status.setTextColor(palette.error, palette.error)
        apply_primary_skin(self.save_button)


class ChatApiConnectionDialog(QDialog):
    """只处理 DeepSeek 密钥，关闭时清空尚未保存的输入。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle('API 连接 · 蕾米埃尔')
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumWidth(480)
        self.resize(520, 370)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(TitleLabel('API 连接', self))
        layout.addWidget(BodyLabel('DeepSeek', self))
        self.key_status: CaptionLabel = CaptionLabel(self)
        self.key_status.setTextFormat(Qt.TextFormat.PlainText)
        self.key_status.setWordWrap(True)
        layout.addWidget(self.key_status)
        self.key_input: PasswordLineEdit = PasswordLineEdit(self)
        self.key_input.setAccessibleName('DeepSeek API 密钥')
        self.key_input.setPlaceholderText('输入新的 DeepSeek API 密钥')
        layout.addWidget(self.key_input)
        privacy = CaptionLabel('密钥由 Windows 加密保存在本机，不会回显。发送消息时连接 DeepSeek；联网搜索也使用该服务，按供应商规则计费。', self)
        privacy.setWordWrap(True)
        layout.addWidget(privacy)
        layout.addStretch()
        footer = QHBoxLayout()
        self.delete_key_button: PushButton = PushButton('删除本机密钥', self)
        footer.addWidget(self.delete_key_button)
        footer.addStretch()
        cancel = PushButton('关闭', self)
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.save_button: PrimaryPushButton = PrimaryPushButton('保存密钥', self)
        self.save_button.setEnabled(False)
        footer.addWidget(self.save_button)
        layout.addLayout(footer)
        self.key_input.textChanged.connect(lambda text: self.save_button.setEnabled(bool(text.strip())))
        self.finished.connect(lambda _: self.key_input.clear())
        apply_control_skin(self)
        self.apply_theme()

    def apply_theme(self) -> None:
        self.setStyleSheet(f'QDialog {{ background: {skin_palette().panel_top}; }}')
        apply_primary_skin(self.save_button)
