"""蕾米埃尔独立安装向导，直接安装随包附带的完整程序。"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from threading import Event
from zipfile import BadZipFile

from PySide6.QtCore import QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from zzz_od.branding import APP_NAME, APP_VERSION
from zzz_od.installer.package_installer import (
    InstallCancelled,
    install_package,
    validate_destination,
)

REPOSITORY = 'https://github.com/ManSui5201314Love/RemielleAssistant'


def resources() -> Path:
    """源码预览和冻结程序共用资源目录约定。"""
    if getattr(sys, 'frozen', False):
        return Path(sys._MEIPASS) / 'resources'
    return Path(__file__).resolve().parents[3]


def payload_files() -> tuple[Path, dict]:
    location = resources() / 'install'
    if not getattr(sys, 'frozen', False):
        location = resources() / 'deploy/dist'
    return location / 'payload.zip', json.loads((location / 'payload-manifest.json').read_text(encoding='utf-8'))


class InstallWorker(QThread):
    progress = Signal(int, str)
    result = Signal(bool, str)

    def __init__(self, target: Path, parent: QDialog) -> None:
        super().__init__(parent)
        self.target: Path = target
        self.cancel_event: Event = Event()

    def run(self) -> None:
        try:
            archive, manifest = payload_files()
            result = install_package(archive, manifest, self.target, self.progress.emit, self.cancel_event.is_set)
        except InstallCancelled as error:
            self.result.emit(False, str(error))
        except (OSError, ValueError, BadZipFile, KeyError, RuntimeError) as error:
            self.result.emit(False, f'安装失败：{error}\n关闭正在运行的小助手后可重试。')
        else:
            self.result.emit(True, str(result))


class RemielleSetupWindow(QDialog):
    """目录选择、校验安装和完成反馈都由本向导维护。"""

    def __init__(self) -> None:
        super().__init__()
        self.worker: InstallWorker | None = None
        self.installed: Path | None = None
        self._closing: bool = False
        self.dark: bool = QApplication.palette().window().color().lightness() < 128
        self.setWindowTitle(f'{APP_NAME} · 安装 {APP_VERSION}')
        self.setWindowIcon(QIcon(str(resources() / 'assets/ui/logo.ico')))
        self.setMinimumSize(740, 570)
        self.resize(780, 600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 24, 30, 20)
        layout.setSpacing(18)
        top = QHBoxLayout()
        self.brand: QLabel = QLabel(f'REMIELLE ASSISTANT  /  {APP_VERSION}', self)
        self.brand.setObjectName('brand')
        top.addWidget(self.brand)
        top.addStretch(1)
        self.theme_button: QPushButton = QPushButton('切换深浅色', self)
        self.theme_button.clicked.connect(self.toggle_theme)
        top.addWidget(self.theme_button)
        layout.addLayout(top)
        self.panel: QFrame = QFrame(self)
        self.panel.setObjectName('panel')
        panel_layout = QVBoxLayout(self.panel)
        panel_layout.setContentsMargins(26, 24, 26, 24)
        panel_layout.setSpacing(14)
        title_row = QHBoxLayout()
        title_column = QVBoxLayout()
        self.title: QLabel = QLabel('让日常，轻一点。', self.panel)
        self.title.setObjectName('title')
        title_column.addWidget(self.title)
        self.subtitle: QLabel = QLabel(f'欢迎安装{APP_NAME}', self.panel)
        title_column.addWidget(self.subtitle)
        title_row.addLayout(title_column, 1)
        icon = QLabel(self.panel)
        icon.setPixmap(self.windowIcon().pixmap(80, 80))
        title_row.addWidget(icon)
        panel_layout.addLayout(title_row)
        self.detail: QLabel = QLabel('完整运行环境随包提供，安装无需另外配置 Python。\n识别模型会在功能需要时，继续从原有资源源下载。', self.panel)
        self.detail.setWordWrap(True)
        panel_layout.addWidget(self.detail)
        panel_layout.addSpacing(10)
        panel_layout.addWidget(QLabel('安装位置', self.panel))
        directory_row = QHBoxLayout()
        default = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'Programs/RemielleAssistant'
        self.directory: QLineEdit = QLineEdit(str(default), self.panel)
        self.directory.setMinimumHeight(36)
        self.directory.setAccessibleName('安装位置')
        directory_row.addWidget(self.directory, 1)
        self.browse_button: QPushButton = QPushButton('选择目录', self.panel)
        self.browse_button.clicked.connect(self.browse)
        directory_row.addWidget(self.browse_button)
        panel_layout.addLayout(directory_row)
        self.hint: QLabel = QLabel('可选择空目录，或本向导已安装的目录。升级保留个人配置、模型和插件。', self.panel)
        self.hint.setWordWrap(True)
        panel_layout.addWidget(self.hint)
        self.progress: QProgressBar = QProgressBar(self.panel)
        self.progress.setRange(0, 100)
        self.progress.hide()
        panel_layout.addWidget(self.progress)
        self.status: QLabel = QLabel('安装过程中可以取消；文件验证通过后才会切换到新版本。', self.panel)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(42)
        panel_layout.addWidget(self.status)
        layout.addWidget(self.panel, 1)
        self.license: QLabel = QLabel('软件遵循 GPL-3.0 许可，人物素材来源与致谢请查看仓库说明。', self)
        self.license.setWordWrap(True)
        layout.addWidget(self.license)
        bottom = QHBoxLayout()
        website = QPushButton('项目主页与帮助', self)
        website.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(REPOSITORY)))
        bottom.addWidget(website)
        bottom.addStretch(1)
        self.cancel_button: QPushButton = QPushButton('取消', self)
        self.cancel_button.clicked.connect(self.cancel)
        bottom.addWidget(self.cancel_button)
        self.install_button: QPushButton = QPushButton('开始安装', self)
        self.install_button.setObjectName('primary')
        self.install_button.setMinimumWidth(144)
        self.install_button.clicked.connect(self.start_or_launch)
        bottom.addWidget(self.install_button)
        layout.addLayout(bottom)
        self.apply_theme()

    def toggle_theme(self) -> None:
        self.dark = not self.dark
        self.apply_theme()

    def apply_theme(self) -> None:
        background, panel_top, panel_bottom, text, muted, edge, accent, button_text = (
            ('#211c31', '#49364f', '#292d48', '#f5edff', '#c7b8d4', '#78618d', '#c6b1f3', '#241b32')
            if self.dark else ('#f2edf8', '#fff5fc', '#e7eafb', '#352c48', '#756780', '#d6c4df', '#8060ac', '#ffffff'))
        self.setStyleSheet(f'''
            QDialog {{ background: {background}; }}
            QLabel {{ color: {text}; background: transparent; font-size: 13px; }}
            QLabel#brand {{ color: {accent}; font-size: 12px; letter-spacing: 2px; }}
            QLabel#title {{ font-size: 28px; font-weight: 600; }}
            QFrame#panel {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {panel_top},stop:1 {panel_bottom}); border: 1px solid {edge}; border-radius: 18px; }}
            QPushButton {{ background: {panel_bottom}; color: {text}; border: 1px solid {edge}; border-radius: 7px; padding: 9px 14px; }}
            QPushButton:hover {{ border-color: {accent}; }}
            QPushButton:disabled {{ color: {muted}; }}
            QPushButton#primary {{ background: {accent}; color: {button_text}; border-color: {accent}; }}
            QLineEdit {{ background: {background}; color: {text}; border: 1px solid {edge}; border-radius: 6px; padding: 4px 8px; }}
            QProgressBar {{ background: {background}; color: {text}; border: 1px solid {edge}; border-radius: 6px; text-align: center; min-height: 20px; }}
            QProgressBar::chunk {{ background: {accent}; border-radius: 5px; }}
        ''')

    def browse(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, '选择安装目录', self.directory.text())
        if directory:
            self.directory.setText(directory)

    def start_or_launch(self) -> None:
        if self.installed is not None:
            try:
                executable = self.installed / 'RemielleAssistant.exe'
                if sys.platform == 'win32':
                    # 使用系统启动动作，使主程序的管理员权限清单正常生效。
                    os.startfile(str(executable))
                else:
                    subprocess.Popen([str(executable)], cwd=self.installed)
            except OSError as error:
                self.status.setText(f'启动失败：{error}\n可检查安装目录或重新安装。')
            else:
                self.close()
            return
        directory = self.directory.text().strip()
        if not directory:
            self.status.setText('请选择安装目录')
            return
        try:
            target = validate_destination(Path(directory))
            payload_files()
        except (OSError, ValueError) as error:
            self.status.setText(str(error))
            return
        self.worker = InstallWorker(target, self)
        self.worker.progress.connect(self.update_progress)
        self.worker.result.connect(self.install_finished)
        self.worker.finished.connect(self.worker_stopped)
        self.directory.setEnabled(False)
        self.browse_button.setEnabled(False)
        self.install_button.setEnabled(False)
        self.progress.setValue(0)
        self.progress.show()
        self.status.setText('正在准备安装…')
        self.worker.start()

    def update_progress(self, value: int, message: str) -> None:
        self.progress.setValue(value)
        self.status.setText(message)

    def install_finished(self, success: bool, message: str) -> None:
        if success:
            self.installed = Path(message)
            self.title.setText('安装完成，准备出发。')
            self.status.setText('已安装完整程序。点击“启动小助手”，或稍后打开安装目录中的 RemielleAssistant.exe。')
            self.install_button.setText('启动小助手')
            self.cancel_button.setText('完成')
        else:
            self.status.setText(message)
            self.directory.setEnabled(True)
            self.browse_button.setEnabled(True)
            self.install_button.setText('重试安装')

    def worker_stopped(self) -> None:
        self.install_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        if self._closing:
            self.close()

    def cancel(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel_event.set()
            self.cancel_button.setEnabled(False)
            self.status.setText('正在取消，等待当前文件安全关闭…')
        else:
            self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker is not None and self.worker.isRunning():
            self._closing = True
            self.cancel()
            event.ignore()
        else:
            event.accept()


def main() -> int:
    parser = argparse.ArgumentParser(description=f'{APP_NAME}安装程序 {APP_VERSION}')
    parser.add_argument('--install-to', type=Path)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--preview', type=Path)
    args = parser.parse_args()
    if args.install_to:
        try:
            archive, manifest = payload_files()
            target = install_package(archive, manifest, args.install_to)
            result = {'success': True, 'target': str(target), 'version': APP_VERSION, 'files': len(manifest['files'])}
        except (OSError, ValueError, BadZipFile, KeyError) as error:
            result = {'success': False, 'error': str(error)}
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        return 0 if result['success'] else 1
    app = QApplication.instance() or QApplication(sys.argv)
    window = RemielleSetupWindow()
    window.show()
    if args.preview:
        args.preview.mkdir(parents=True, exist_ok=True)
        def capture() -> None:
            for dark in (False, True):
                window.dark = dark
                window.apply_theme()
                app.processEvents()
                window.grab().save(str(args.preview / f'installer-{"dark" if dark else "light"}.png'))
            window.close()
        QTimer.singleShot(300, capture)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
