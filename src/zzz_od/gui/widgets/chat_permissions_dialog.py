"""本机权限以资源为单位编辑，授予、取消和撤销都不经过模型。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CheckBox,
    FluentIcon,
    ListWidget,
    PrimaryPushButton,
    PushButton,
)

from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import apply_control_skin, skin_palette

_CHOICES = {
    'list': '查看文件名', 'read': '读文本', 'create': '新建文件或文件夹',
    'change': '修改、移动或改名', 'delete': '永久删除文件', 'launch': '启动这个程序',
}


class ChatPermissionsDialog(QDialog):
    def __init__(self, controller, parent: QWidget) -> None:
        super().__init__(parent)
        self.controller = controller
        self.access = controller.desktop_access
        self.account = controller.account_id
        self.session = controller.current_conversation_id
        self.setWindowTitle('电脑权限 · 蕾米埃尔')
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(730, 510)
        self.setStyleSheet(f'ChatPermissionsDialog {{ background: {skin_palette().canvas}; }}')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(14)
        heading = RemiellePageHeader('电脑权限', self)
        layout.addWidget(heading)
        self.add_folder = PushButton(FluentIcon.FOLDER_ADD, '选文件夹', self)
        self.add_program = PushButton(FluentIcon.APPLICATION, '选程序', self)
        self.add_folder.clicked.connect(lambda: self.choose(False))
        self.add_program.clicked.connect(lambda: self.choose(True))
        heading.add_action(self.add_folder)
        heading.add_action(self.add_program)
        notice = CaptionLabel('只对当前账号生效。授权的位置名称、读取的文件名或正文会发给当前模型。', self)
        notice.setWordWrap(True)
        layout.addWidget(notice)
        self.resources = ListWidget(self)
        self.resources.setMinimumHeight(70)
        self.resources.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.resources.setAccessibleName('已授权的本机位置')
        layout.addWidget(self.resources, 1)
        self.resources.setMaximumHeight(156)
        self.target = BodyLabel(self)
        self.target.setTextFormat(Qt.TextFormat.PlainText)
        self.target.setWordWrap(True)
        self.target.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.target)
        grid = QGridLayout()
        self.boxes = {}
        for index, (key, title) in enumerate(_CHOICES.items()):
            box = self.boxes[key] = CheckBox(title, self)
            grid.addWidget(box, index // 3, index % 3)
        layout.addLayout(grid)
        self.automatic = CheckBox('查看和新建时免确认', self)
        self.remember = CheckBox('下次对话继续允许', self)
        flags = QHBoxLayout()
        flags.addWidget(self.automatic)
        flags.addWidget(self.remember)
        layout.addLayout(flags)
        hint = CaptionLabel('修改、移动、启动和永久删除每次都要确认。删除不经过回收站。', self)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.status = CaptionLabel(self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.remove_button = PushButton('撤销所选', self)
        self.clear_button = PushButton('全部撤销', self)
        self.save_button = PrimaryPushButton('保存授权', self)
        self.remove_button.clicked.connect(self.revoke)
        self.clear_button.clicked.connect(self.clear_all)
        self.save_button.clicked.connect(self.save)
        close = PushButton('关闭', self)
        close.clicked.connect(self.reject)
        for button in (self.remove_button, self.clear_button, None, close, self.save_button):
            if button is None:
                actions.addStretch()
            else:
                actions.addWidget(button)
        layout.addLayout(actions)
        apply_control_skin(self)
        self.resources.currentRowChanged.connect(self.select)
        self.controller.changed.connect(self._check_account)
        self.controller.busy_changed.connect(self._busy)
        self.refresh()

    def _check_account(self) -> bool:
        if (self.account != self.controller.account_id or self.session != self.controller.current_conversation_id):
            self.reject()
            return False
        return True

    def _busy(self, busy: bool) -> None:
        for item in (self.add_folder, self.add_program, self.save_button):
            item.setEnabled(not busy and not self.failed and (item != self.save_button or self.path is not None))

    def refresh(self, selected: Path | None = None) -> None:
        self.rules, self.failed = (), False
        self.status.clear()
        try:
            self.rules = self.access.snapshot(self.account)
        except (ValueError, OSError):
            self.status.setText('无法验证已有权限，已暂停电脑操作。可全部撤销后重新选择。')
            self.failed = True
        self.resources.clear()
        current = -1
        for i, rule in enumerate(self.rules):
            name = Path(rule.path)
            duration = '已记住' if rule.remember else '仅本次对话'
            labels = '、'.join(_CHOICES[key] for key in rule.rights)
            self.resources.addItem(f'{name.name}    ·    {duration}    ·    {labels}')
            self.resources.item(i).setToolTip(rule.path)
            if name == selected:
                current = i
        self.resources.setCurrentRow(current if current >= 0 else (0 if self.rules else -1))
        self.select(self.resources.currentRow())
        self.clear_button.setEnabled(bool(self.rules) or self.failed)

    def select(self, index: int) -> None:
        rule = self.rules[index] if 0 <= index < len(self.rules) else None
        self._show(Path(rule.path) if rule else None, rule.program if rule else False, rule)

    def choose(self, program: bool) -> None:
        text = (QFileDialog.getOpenFileName(self, '选择可启动的程序', '', '程序 (*.exe)')[0] if program
                else QFileDialog.getExistingDirectory(self, '选择允许访问的文件夹'))
        if not text or not self._check_account():
            return
        path = Path(text)
        self.resources.setCurrentRow(-1)
        for index, rule in enumerate(self.rules):
            if path == Path(rule.path):
                self.resources.setCurrentRow(index)
                return
        self._show(path, program, None)

    def _show(self, path, program, rule) -> None:
        self.path, self.program = path, program
        self.target.setText(str(path) if path else '尚未授权。先选一个文件夹或程序。')
        self.resources.setVisible(bool(self.rules))
        if not self.failed:
            self.status.clear()
        self.remove_button.setEnabled(rule is not None)
        for key, box in self.boxes.items():
            box.setVisible((key == 'launch') == program)
            box.setEnabled(path is not None)
            box.setChecked(bool(rule and key in rule.rights))
        self.automatic.setVisible(not program)
        self.automatic.setEnabled(path is not None)
        self.automatic.setChecked(bool(rule and rule.automatic))
        self.remember.setEnabled(path is not None)
        self.remember.setChecked(bool(rule and rule.remember))
        self._busy(self.controller.busy)

    def save(self) -> None:
        if not self._check_account() or self.path is None or self.controller.busy:
            return
        try:
            rights = tuple(k for k, b in self.boxes.items() if b.isChecked() and (k == 'launch') == self.program)
            grant = self.access.grant(self.path, rights, remember=self.remember.isChecked(),
                                      automatic=not self.program and self.automatic.isChecked())
            others = tuple(r for r in self.rules if Path(r.path) != self.path)
            self.access.save(self.account, self.rules, (*others, grant))
            self.refresh(self.path)
            if not self.failed:
                self.status.setText('已保存。' + ('可在此撤销。' if grant.remember else '切换对话或退出后失效。'))
        except (OSError, ValueError, TimeoutError) as error:
            self.status.setText(str(error))

    def revoke(self) -> None:
        if not self._check_account() or self.resources.currentRow() < 0:
            return
        try:
            self.access.save(self.account, self.rules, tuple(r for r in self.rules if Path(r.path) != self.path))
            self.refresh()
        except (OSError, ValueError, TimeoutError) as error:
            self.status.setText(str(error))

    def clear_all(self) -> None:
        if QMessageBox.question(self, '全部撤销', '撤销当前账号全部电脑权限？') != QMessageBox.StandardButton.Yes:
            return
        if self._check_account():
            try:
                self.access.clear(self.account)
                self.refresh()
            except (OSError, ValueError, TimeoutError) as error:
                self.status.setText(str(error))
