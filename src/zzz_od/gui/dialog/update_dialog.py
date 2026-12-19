"""在助手里阅读更新信、下载和交接安装，不渲染外部 HTML。"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    TextEdit,
    TitleLabel,
    qconfig,
)

from zzz_od.branding import APP_VERSION
from zzz_od.gui.widgets.remielle_theme import apply_primary_skin, skin_palette
from zzz_od.release_notes import CURRENT_RELEASE_NOTES, letter_for_release
from zzz_od.update_service import ReleaseInfo


class UpdateDialog(QDialog):
    """按钮只发出意图，由控制器负责异步工作和安装前置检查。"""

    download_requested = Signal()
    install_requested = Signal()
    cancel_requested = Signal()
    release_requested = Signal()

    def __init__(self, release: ReleaseInfo | None, can_install: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.release: ReleaseInfo | None = release
        self._downloading: bool = False
        self._ready: bool = False
        self.setObjectName('RemielleUpdateDialog')
        self.setWindowTitle('蕾米埃尔的更新信')
        self.resize(640, 660)
        self.setMinimumSize(480, 440)
        column = QVBoxLayout(self)
        column.setContentsMargins(26, 24, 26, 22)
        column.setSpacing(14)
        column.addWidget(TitleLabel('蕾米埃尔的更新信', self))
        version = f'{APP_VERSION} → {release.version}' if release else f'当前版本 {APP_VERSION}'
        self.version_label: BodyLabel = BodyLabel(version, self)
        column.addWidget(self.version_label)
        self.notes: TextEdit = TextEdit(self)
        self.notes.setReadOnly(True)
        self.notes.setPlainText(letter_for_release(release.version, release.notes) if release else CURRENT_RELEASE_NOTES)
        column.addWidget(self.notes, 1)
        self.status_label: CaptionLabel = CaptionLabel(self)
        self.status_label.setWordWrap(True)
        column.addWidget(self.status_label)
        self.progress_bar: ProgressBar = ProgressBar(self)
        self.progress_bar.hide()
        column.addWidget(self.progress_bar)
        row = QHBoxLayout()
        self.release_button: PushButton = PushButton('查看 GitHub 发行页', self)
        self.release_button.clicked.connect(self.release_requested)
        row.addWidget(self.release_button)
        row.addStretch(1)
        self.cancel_button: PushButton = PushButton('稍后', self)
        self.cancel_button.clicked.connect(self._cancel_or_close)
        row.addWidget(self.cancel_button)
        self.install_button: PrimaryPushButton = PrimaryPushButton('下载更新', self)
        self.install_button.clicked.connect(self._request_action)
        apply_primary_skin(self.install_button)
        row.addWidget(self.install_button)
        column.addLayout(row)
        if release is None:
            self.install_button.hide()
            self.cancel_button.setText('读完了')
            self.status_label.setText('这封信随本次安装一起保存；以后也可以从工具箱重新打开。')
        elif not can_install:
            self.install_button.setEnabled(False)
            self.status_label.setText('当前为源码或未登记的便携目录，请到发行页下载独立安装包；源码目录不会被覆盖。')
        elif release.installer is None:
            self.install_button.setEnabled(False)
            self.status_label.setText('发行附件还没有可验证的安装包，请稍后重试或查看发行页。')
        else:
            self.status_label.setText(f'安装包 {release.installer.size / 1024 / 1024:.1f} MB · 下载后校验 SHA-256 · 安装前退出助手')
        qconfig.themeChanged.connect(self._apply_theme)
        self._apply_theme()

    def _apply_theme(self) -> None:
        """沿用主程序的深浅紫色材质，并保持文字可读。"""
        palette = skin_palette()
        self.setStyleSheet(f'QDialog#RemielleUpdateDialog {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {palette.hero_top},stop:1 {palette.hero_bottom}); }}')

    def _request_action(self) -> None:
        """下载成功后同一个主按钮改为交接安装。"""
        if self._ready:
            self.install_requested.emit()
        else:
            self.download_requested.emit()

    def _cancel_or_close(self) -> None:
        """取消下载后保留窗口与重试入口，稍后仅关闭提示。"""
        if self._downloading:
            self.cancel_requested.emit()
            self.cancel_button.setEnabled(False)
            self.status_label.setText('正在取消下载，请稍等……')
        else:
            self.close()

    def set_downloading(self) -> None:
        """禁止重复下载并展示持续进度。"""
        self._downloading = True
        self._ready = False
        self.install_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.cancel_button.setText('取消下载')
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.status_label.setText('正在准备下载，完成后会核对文件……')

    def set_progress(self, progress: float, message: str) -> None:
        """后台进度只通过主线程调用更新控件。"""
        self.progress_bar.setValue(round(max(0, min(1, progress)) * 100))
        self.status_label.setText(message)

    def set_ready(self) -> None:
        """校验完成仍需用户点击安装，不擅自关闭程序。"""
        self._downloading = False
        self._ready = True
        self.progress_bar.setValue(100)
        self.install_button.setText('安装并退出助手')
        self.install_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        self.cancel_button.setText('稍后')
        self.status_label.setText('下载与校验已完成。安装器会等待助手退出，再由你确认升级。')

    def set_error(self, message: str) -> None:
        """失败时恢复重试入口，不能显示为成功。"""
        self._downloading = False
        self._ready = False
        self.install_button.setText('重试下载')
        self.install_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        self.cancel_button.setText('稍后')
        self.status_label.setText(message)

    def closeEvent(self, event: QCloseEvent) -> None:
        """关闭提示会请求取消下载；控制器仍安全接收后台收尾结果。"""
        if self._downloading:
            self.cancel_requested.emit()
        super().closeEvent(event)

    def reject(self) -> None:
        """Esc 与窗口关闭走相同的取消路径。"""
        self.close()
