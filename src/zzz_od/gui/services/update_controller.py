"""更新的 Qt 宿主：后台只处理网络和文件，所有界面变化回到主线程。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from threading import Event, Thread
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget

from one_dragon.utils.log_utils import log
from one_dragon.utils.os_utils import get_work_dir
from zzz_od.branding import APP_VERSION
from zzz_od.gui.dialog.update_dialog import UpdateDialog
from zzz_od.update_service import (
    REPOSITORY,
    ReleaseInfo,
    UpdateCancelled,
    UpdateError,
    UpdateService,
    installer_command,
    is_newer,
)

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class _UpdateSignals(QObject):
    """不从属于窗口，后台退出时发信号不会访问已销毁的 Qt 对象。"""

    checked = Signal(object, str)
    downloaded = Signal(object, str)
    progress = Signal(float, str)
    prepared = Signal(object, str)


class UpdateController(QObject):
    """每次启动检查一次，手动可重试；下载完成后由用户选择安装。"""

    state_changed = Signal(str, bool)
    notice = Signal(str, str)

    def __init__(self, ctx: ZContext, window: QWidget, service: UpdateService | None = None,
                 cache_dir: Path | None = None, frozen: bool | None = None,
                 installation_dir: Path | None = None) -> None:
        super().__init__(window)
        self.ctx: ZContext = ctx
        self.window: QWidget = window
        self.service: UpdateService = service or UpdateService(ctx.env_config.personal_proxy if ctx.env_config.is_personal_proxy else None)
        self.cache_dir: Path = cache_dir or Path(os.environ.get('LOCALAPPDATA', str(Path.home() / '.cache'))) / 'RemielleAssistant' / 'Updates'
        self.frozen: bool = bool(getattr(sys, 'frozen', False)) if frozen is None else frozen
        self.installation_dir: Path = installation_dir or (Path(sys.executable).parent if self.frozen else Path(get_work_dir()))
        self.dialog: UpdateDialog | None = None
        self.latest: ReleaseInfo | None = None
        self.downloaded_path: Path | None = None
        self.downloaded_release: ReleaseInfo | None = None
        self.status: str = '每次打开助手时自动检查 GitHub 正式版'
        self.busy: bool = False
        self._closed: bool = False
        self._startup_checked: bool = False
        self._startup_notes: bool = False
        self._manual: bool = False
        self._check_cancel: Event = Event()
        self._prepare_cancel: Event = Event()
        self._download_signal: dict[str, str | None] = {}
        self._signals: _UpdateSignals = _UpdateSignals()
        self._signals.checked.connect(self._on_checked, Qt.ConnectionType.QueuedConnection)
        self._signals.downloaded.connect(self._on_downloaded, Qt.ConnectionType.QueuedConnection)
        self._signals.progress.connect(self._on_progress, Qt.ConnectionType.QueuedConnection)
        self._signals.prepared.connect(self._on_prepared, Qt.ConnectionType.QueuedConnection)

    def _state(self, status: str, busy: bool = False) -> None:
        """同步工具箱的状态与检查按钮。"""
        self.status, self.busy = status, busy
        self.state_changed.emit(status, busy)

    def check_startup(self) -> None:
        """不记住被忽略的版本，下次打开仍会检查。"""
        if self._startup_checked or self._closed:
            return
        self._startup_checked = True
        self._startup_notes = self.ctx.env_config.get('remielle_changelog_version', '') != APP_VERSION
        self.check(manual=False)

    def check(self, manual: bool = True) -> None:
        """匿名网络工作放入可取消的后台线程，不阻塞 Qt 事件循环。"""
        if self._closed or self.busy:
            return
        self._manual = manual
        self._check_cancel = Event()
        cancel, service, signals = self._check_cancel, self.service, self._signals
        self._state('正在检查 GitHub 正式版……', True)

        def work() -> None:
            """信号桥由线程持有；接收窗口销毁后 Qt 自动断开连接。"""
            try:
                release = service.fetch_latest(cancel)
            except (UpdateError, OSError) as error:
                signals.checked.emit(None, str(error))
            except Exception:
                log.exception('版本检查出现未预期错误')
                signals.checked.emit(None, '版本检查失败，请查看日志并在工具箱重试')
            else:
                signals.checked.emit(release, '')

        Thread(target=work, name='remielle-update-check', daemon=True).start()

    @Slot(object, str)
    def _on_checked(self, release: ReleaseInfo | None, error: str) -> None:
        """网络失败保留错误；只有真实可比较版本才能判断是否最新。"""
        if self._closed:
            return
        if error:
            self._state(f'检查失败：{error}')
            log.warning('小助手版本检查失败：%s', error)
            if self._manual:
                self.notice.emit('更新检查失败', error)
        else:
            self.latest = release
            if is_newer(release.version):
                self._state(f'发现新版本 {release.version}')
                self._show_dialog(release)
                return
            self._state(f'当前 {APP_VERSION} 已是最新正式版' if release.version == APP_VERSION else f'当前构建 {APP_VERSION}，无需安装旧版 {release.version}')
            if self._manual:
                self.notice.emit('版本检查完成', self.status)
        if self._startup_notes:
            self.show_current_notes()

    def _can_install(self) -> bool:
        """已登记的独立发行安装才允许原地替换。"""
        if not self.frozen:
            return False
        try:
            marker = json.loads((self.installation_dir / '.remielle-install.json').read_text(encoding='utf-8'))
            return isinstance(marker, dict) and marker.get('app') == 'RemielleAssistant'
        except (OSError, ValueError):
            return False

    def _show_dialog(self, release: ReleaseInfo | None) -> None:
        """同一时刻只有一封更新信，旧窗口不继续接收进度。"""
        if self.dialog is not None:
            self.dialog.close()
            self.dialog.deleteLater()
        self.dialog = UpdateDialog(release, self._can_install(), self.window)
        self.dialog.download_requested.connect(self.download)
        self.dialog.install_requested.connect(self.install_download)
        self.dialog.cancel_requested.connect(self.cancel_download)
        self.dialog.release_requested.connect(self.open_release_page)
        self.dialog.show()
        self.dialog.raise_()

    def show_current_notes(self) -> None:
        """本次安装的更新信离线可读，升级后首次启动自动递送。"""
        if self._closed or self.busy:
            return
        self._show_dialog(None)
        self._startup_notes = False
        try:
            self.ctx.env_config.update('remielle_changelog_version', APP_VERSION)
        except (OSError, ValueError) as error:
            log.warning('保存更新说明阅读状态失败：%s', error)
            self.notice.emit('更新说明状态未保存', str(error))

    def open_release_page(self) -> None:
        """所有外部入口固定到自有仓库。"""
        url = self.dialog.release.html_url if self.dialog is not None and self.dialog.release else f'{REPOSITORY}/releases'
        if not QDesktopServices.openUrl(QUrl(url)):
            self.notice.emit('发行页未打开', '请在浏览器打开工具箱中提供的本项目 GitHub 地址。')

    def download(self) -> None:
        """一次只允许一个下载，源代码运行时不替换工作树。"""
        if self._closed or self.busy or self.dialog is None or self.dialog.release is None or not self._can_install():
            return
        release = self.dialog.release
        self._download_signal = {}
        signal, service, cache_dir, signals = self._download_signal, self.service, self.cache_dir, self._signals
        self.downloaded_release = release
        self.downloaded_path = None
        self.dialog.set_downloading()
        self._state(f'正在下载 {release.version}……', True)

        def work() -> None:
            """沿用原子下载器，取消后不留下可执行的半包结果。"""
            try:
                path = service.download(release, cache_dir, signal, signals.progress.emit)
            except (UpdateError, OSError) as error:
                signals.downloaded.emit(None, str(error))
            except Exception:
                log.exception('更新下载出现未预期错误')
                signals.downloaded.emit(None, '更新下载失败，请查看日志并重试')
            else:
                signals.downloaded.emit(path, '')

        Thread(target=work, name='remielle-update-download', daemon=True).start()

    @Slot(float, str)
    def _on_progress(self, progress: float, message: str) -> None:
        """忽略退出后到达的回调，控件仅在主线程更新。"""
        if not self._closed and self.dialog is not None:
            self.dialog.set_progress(progress, message)

    @Slot(object, str)
    def _on_downloaded(self, path: Path | None, error: str) -> None:
        """错误与取消恢复按钮，完整包等待用户选择安装时机。"""
        if self._closed:
            return
        if error:
            self._state(error)
            if self.dialog is not None:
                self.dialog.set_error(error)
            log.info('小助手更新下载未完成：%s', error)
        else:
            self.downloaded_path = path
            self._state('更新包已下载并通过校验，等待安装')
            if self.dialog is not None:
                self.dialog.set_ready()

    def cancel_download(self) -> None:
        """取消本产品更新下载或安装前检查，不影响模型资源队列。"""
        self._download_signal['signal'] = 'cancel'
        self._prepare_cancel.set()

    def install_download(self) -> None:
        """任务空闲且重新验包成功后才启动安装器，等待旧进程自然退出。"""
        if self._closed or self.busy or self.dialog is None or self.downloaded_path is None or self.downloaded_release is None:
            return
        queue = getattr(self.window, 'download_queue', None)
        if self.ctx.run_context.is_busy or (queue is not None and queue.has_active_tasks()):
            self.dialog.status_label.setText('请等待当前任务和资源下载结束，再点击安装；下载好的更新包会保留。')
            return
        self._prepare_cancel = Event()
        release, path, target, pid = self.downloaded_release, self.downloaded_path, self.installation_dir, os.getpid()
        signals, cancel = self._signals, self._prepare_cancel
        self.dialog.set_downloading()
        self.dialog.cancel_button.setText('取消校验')
        self.dialog.status_label.setText('正在重新校验安装包，请稍等……')
        self._state('正在进行安装前校验……', True)

        def prepare() -> None:
            """大文件摘要在后台计算，结束后仍回到主线程重新检查任务。"""
            try:
                command = installer_command(release, path, target, pid)
                if cancel.is_set():
                    raise UpdateCancelled('已取消安装前校验')
            except (UpdateError, OSError) as error:
                signals.prepared.emit(None, str(error))
            except Exception:
                log.exception('安装前校验出现未预期错误')
                signals.prepared.emit(None, '安装前校验失败，请查看日志并重试')
            else:
                signals.prepared.emit(command, '')

        Thread(target=prepare, name='remielle-update-verify', daemon=True).start()

    @Slot(object, str)
    def _on_prepared(self, command: list[str] | None, error: str) -> None:
        """校验期间新启动的任务和取消请求都能阻止交接。"""
        if self._closed:
            return
        self._state(error or '安装前校验完成')
        if self.dialog is None:
            return
        if self._prepare_cancel.is_set():
            self.dialog.set_ready()
            self.dialog.status_label.setText('已取消安装前校验；更新包已保留，可稍后重新安装。')
            return
        if error:
            self.downloaded_path = None
            self.dialog.set_error(f'无法启动更新安装：{error}')
            self.notice.emit('更新安装未启动', error)
            return
        self.dialog.set_ready()
        queue = getattr(self.window, 'download_queue', None)
        if self.ctx.run_context.is_busy or (queue is not None and queue.has_active_tasks()):
            self.dialog.status_label.setText('校验期间有任务或资源下载开始，请等待结束后再安装。')
            return
        try:
            subprocess.Popen(command, cwd=self.cache_dir, close_fds=True)
        except OSError as error:
            self.dialog.set_error(f'无法启动更新安装：{error}')
            self.notice.emit('更新安装未启动', str(error))
            return
        self.dialog.install_button.setEnabled(False)
        self.dialog.status_label.setText('安装器已打开，正在退出助手；请在安装器中确认升级。')
        self.window.close()

    def shutdown(self) -> None:
        """取消工作并禁止迟到提示；后台不持有窗口，不阻止正常退出。"""
        self._closed = True
        self._check_cancel.set()
        self.cancel_download()
        if self.dialog is not None:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None
