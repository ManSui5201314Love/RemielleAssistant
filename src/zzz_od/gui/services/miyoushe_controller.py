"""米游社扫码界面状态；网络不阻塞 Qt，迟到的结果不能写回。"""
from __future__ import annotations

import time
from threading import Event, Thread
from typing import Any
from uuid import uuid4

from PySide6.QtCore import QObject, Qt, Signal, Slot

from one_dragon.utils.log_utils import log
from zzz_od.miyoushe.client import MiyousheError
from zzz_od.miyoushe.service import MiyousheService


class MiyousheController(QObject):
    """账号管理、主聊天和桌宠共用的单个扫码流程。"""

    changed = Signal()
    _progress = Signal(str, str, str)
    _finished = Signal(str, object)

    def __init__(self, service: MiyousheService, account: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.service: MiyousheService = service
        self.account: int = account
        self.snapshot: dict[str, Any] = {}
        self.state: str = 'not_logged_in'
        self.status_text: str = ''
        self.qr_url: str = ''
        self.notes: dict[str, Any] = {}
        self.dashboard: dict[str, Any] = {}
        self._dashboard_attempts: dict[tuple[int, str], float] = {}
        self._version: tuple[Any, ...] | None = None
        self.action: str = ''
        self._job: str = ''
        self._cancel: Event = Event()
        self._closed: Event = Event()
        self._thread: Thread | None = None
        self._progress.connect(self._on_progress, Qt.ConnectionType.QueuedConnection)
        self._finished.connect(self._on_finished, Qt.ConnectionType.QueuedConnection)
        self.reload()

    @property
    def busy(self) -> bool:
        return bool(self._job)

    @Slot()
    def reload(self) -> None:
        if self._closed.is_set():
            return
        self._version = self.service.snapshot_version(self.account)
        self.snapshot = self.service.snapshot(self.account)
        self.notes = self.snapshot.get('notes', {})
        self.dashboard = self.snapshot.get('dashboard', {})
        if not self.notes and self.dashboard:
            section = self.dashboard.get('sections', {}).get('notes', {})
            if section.get('ok'):
                self.notes = {**section['data'], 'observed_at': self.dashboard.get('observed_at')}
        if not self.busy:
            self.state = self.snapshot['state']
            self.status_text = self.snapshot.get('error') or {
                'connected': '扫码绑定已保存。游戏数据按米游社查询时的快照显示。',
                'no_roles': '已登录，但没有找到绝区零角色。请检查米游社 App 的游戏绑定。',
                'role_required': '已登录。请选择与当前小助手账号对应的角色。',
            }.get(self.state, '')
        self.changed.emit()

    def start_login(self) -> bool:
        return self._start('login')

    def refresh_notes(self) -> bool:
        return self._start('notes')

    def refresh_dashboard(self) -> bool:
        """手动刷新所有战绩，共用现有工作线程和取消状态。"""
        return self._start('dashboard')

    def ensure_dashboard(self) -> bool:
        """主页可见时自动同步；失败后至少一分钟才自动重试。"""
        if self.busy or self._closed.is_set():
            return False
        if self._version != self.service.snapshot_version(self.account):
            self.reload()
        if self.busy or self._closed.is_set() or self.snapshot.get('state') != 'connected':
            return False
        if self.dashboard and not self.snapshot.get('dashboard_stale'):
            return False
        role = self.snapshot.get('selected_role') or {}
        key = (self.account, role.get('uid', ''))
        now = time.monotonic()
        if now - self._dashboard_attempts.get(key, -60) < 60:
            return False
        self._dashboard_attempts[key] = now
        return self.refresh_dashboard()

    def _start(self, action: str) -> bool:
        if self._closed.is_set() or self.busy:
            return False
        self._cancel = Event()
        self.action = action
        self._job = uuid4().hex
        self.qr_url = ''
        self.state, self.status_text = 'loading', ('正在获取二维码…' if action == 'login' else
                                                '正在同步战绩、代理人、邦布和调频记录…' if action == 'dashboard'
                                                else '正在查询游戏便笺…')
        self.changed.emit()
        self._thread = Thread(target=self._run, args=(self._job, self.account, action, self._cancel),
                              name='remielle-miyoushe', daemon=True)
        self._thread.start()
        return True

    def _run(self, job: str, account: int, action: str, cancel: Event) -> None:
        result: dict[str, Any]
        try:
            if action in {'notes', 'dashboard'}:
                name = 'get_miyoushe_dashboard' if action == 'dashboard' else 'get_miyoushe_notes'
                result = {'action': action, 'result': self.service.query(account, name, {}, cancel, force=True)}
            else:
                qr = self.service.client.create_qr(cancel)
                if not self._closed.is_set() and not cancel.is_set():
                    self._progress.emit(job, 'pending', qr.url)
                deadline = time.monotonic() + 180
                while True:
                    if cancel.is_set():
                        raise MiyousheError('cancelled', '扫码已取消')
                    if time.monotonic() >= deadline:
                        raise MiyousheError('qr_expired', '二维码已过期，请重新获取')
                    state, auth = self.service.client.poll_qr(qr, cancel)
                    if state == 'expired':
                        raise MiyousheError('qr_expired', '二维码已过期，请重新获取')
                    if state == 'confirmed' and auth is not None:
                        roles = self.service.client.roles(auth, cancel)
                        result = {'action': 'login', 'auth': auth, 'roles': roles}
                        break
                    if not self._closed.is_set() and not cancel.is_set():
                        self._progress.emit(job, state, qr.url)
                    cancel.wait(2)
        except MiyousheError as error:
            result = {'error': str(error), 'state': error.kind}
        except Exception as error:
            log.error('米游社工作线程异常，类型：%s', type(error).__name__)
            result = {'error': '米游社处理发生异常，请稍后重试', 'state': 'error'}
        if not self._closed.is_set():
            self._finished.emit(job, result)

    @Slot(str, str, str)
    def _on_progress(self, job: str, state: str, url: str) -> None:
        if self._closed.is_set() or self._job != job or self._cancel.is_set():
            return
        self.qr_url, self.state = url, state
        self.status_text = '已扫码，请在米游社 App 确认登录。' if state == 'scanned' else '请用米游社 App 扫码，在手机上确认登录。'
        self.changed.emit()

    @Slot(str, object)
    def _on_finished(self, job: str, result: dict[str, Any]) -> None:
        if self._closed.is_set() or self._job != job:
            return
        cancelled = self._cancel.is_set()
        self._job, self.qr_url, self._thread, self.action = '', '', None, ''
        if cancelled:
            self.reload()
            return
        try:
            if result.get('action') == 'login':
                self.service.bind(self.account, result['auth'], result['roles'])
            self.reload()
            outcome = result.get('result', result)
            if outcome.get('ok') is False or 'error' in outcome:
                self.state = outcome.get('state', 'error')
                self.status_text = outcome['error']
                self.changed.emit()
        except (ValueError, OSError) as error:
            self.state, self.status_text = 'error', str(error)
            self.changed.emit()

    def select_role(self, uid: str) -> bool:
        if self.busy or self._closed.is_set():
            return False
        try:
            self.service.select_role(self.account, uid)
            self.reload()
            return True
        except (ValueError, OSError) as error:
            self.state, self.status_text = 'error', str(error)
            self.changed.emit()
            return False

    def cancel(self) -> None:
        if not self.busy:
            return
        self._cancel.set()
        self.qr_url = ''
        self.state, self.status_text = 'cancelling', '正在取消，等待当前网络请求返回…'
        self.changed.emit()

    def account_changed(self, account: int) -> None:
        self.cancel()
        self.account = account
        self.snapshot, self.notes, self.dashboard = {}, {}, {}
        self.reload()

    def logout(self) -> bool:
        return self.remove_account_binding(self.account)

    def remove_account_binding(self, account: int) -> bool:
        """删除本地账号前清理绑定；编号复用不能继承凭据或迟到的登录。"""
        if self._closed.is_set():
            return False
        if account == self.account:
            self.cancel()
        try:
            self.service.logout(account)
            if account == self.account:
                self.reload()
            return True
        except (ValueError, OSError):
            if account == self.account:
                self.state, self.status_text = 'error', '米游社本地登录未能清除，请检查目录权限后重试'
                self.changed.emit()
            return False

    def shutdown(self) -> None:
        self._cancel.set()
        self._closed.set()
        self._job, self.qr_url, self._thread, self.action = '', '', None, ''
