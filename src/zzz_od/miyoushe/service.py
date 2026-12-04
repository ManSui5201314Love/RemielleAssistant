"""界面与 AI 共用米游社绑定、缓存和失效状态。"""
from __future__ import annotations

import time
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime
from threading import Event, RLock
from typing import Any

from zzz_od.miyoushe.client import MiyousheClient, MiyousheError
from zzz_od.miyoushe.models import Credentials, Role
from zzz_od.miyoushe.store import Binding, MiyousheStore

MIYOUSHE_TOOL_NAMES: frozenset[str] = frozenset({'get_miyoushe_account', 'get_miyoushe_notes'})
MIYOUSHE_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {'type': 'function', 'function': {
        'name': name, 'description': description,
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    }} for name, description in (
        ('get_miyoushe_account', '读取当前小助手账号已扫码绑定的绝区零角色及选中角色；本地绑定记录，不验证当前登录有效性。未登录请引导用户点击米游社入口扫码，不索要Cookie。'),
        ('get_miyoushe_notes', '查询当前已选定角色的米游社游戏便笺：电量、活跃度、刮刮卡、录像店及部分周常。最多复用60秒内缓存，返回来源与查询时间。过期或验证要求如实说明；不能作为自动化任务已完成的证明。'),
    )
]


class MiyousheService:
    """锁仅覆盖本地状态读写，网络不占锁；返回前重新核对绑定身份。"""

    def __init__(self, store: MiyousheStore, client: MiyousheClient | None = None) -> None:
        self.store: MiyousheStore = store
        self.client: MiyousheClient = client or MiyousheClient()
        self._lock: RLock = RLock()
        self._epochs: dict[int, int] = {}
        self._expired: set[int] = set()
        self._cache: dict[int, tuple[float, dict[str, Any]]] = {}
        self._inflight: set[int] = set()

    def _invalidate(self, account: int) -> None:
        self._epochs[account] = self._epochs.get(account, 0) + 1
        self._cache.pop(account, None)
        self._expired.discard(account)

    def bind(self, account: int, auth: Credentials, roles: list[Role]) -> None:
        """单角色自动选中，多角色留给用户决定；保存失败保留旧会话。"""
        with self._lock:
            self.store.save(account, auth, roles, roles[0].uid if len(roles) == 1 else '')
            self._invalidate(account)

    def select_role(self, account: int, uid: str) -> None:
        with self._lock:
            binding = self.store.load(account)
            if binding is None:
                raise ValueError('请先扫码登录米游社')
            if uid not in {role.uid for role in binding.roles}:
                raise ValueError('所选角色不属于当前米游社账号')
            self.store.save(account, binding.auth, binding.roles, uid)
            self._invalidate(account)

    def logout(self, account: int) -> None:
        """只退出小助手本机绑定，不操作米游社其他设备。"""
        with self._lock:
            self.store.delete(account)
            self._invalidate(account)

    def snapshot(self, account: int) -> dict[str, Any]:
        """不联网的有限快照；从这里开始就没有凭据字段。"""
        with self._lock:
            try:
                binding = self.store.load(account)
            except (ValueError, OSError) as error:
                return {'ok': False, 'state': 'error', 'error': str(error), 'roles': [], 'selected_role': None}
            if binding is None:
                return {'ok': False, 'state': 'not_logged_in', 'error': '请点击「米游社」入口，用米游社 App 扫码登录', 'roles': [], 'selected_role': None}
            state = ('expired' if account in self._expired else 'no_roles' if not binding.roles
                     else 'connected' if binding.selected else 'role_required')
            result: dict[str, Any] = {
                'ok': state != 'expired', 'state': state,
                'roles': [asdict(role) for role in binding.roles],
                'selected_role': asdict(binding.selected) if binding.selected else None,
                'source': '本机扫码绑定记录，未实时验证登录有效性',
            }
            if state == 'expired':
                result['error'] = '米游社登录已失效，请重新扫码'
            cached = self._cache.get(account)
            if cached is not None and time.monotonic() - cached[0] < 60:
                result['notes'] = deepcopy(cached[1])
            return result

    def query(self, account: int, name: str, arguments: dict[str, Any], cancel: Event,
              force: bool = False) -> dict[str, Any]:
        """只接受当前账号与空参数，模型不能指定其他账号、UID 或网络地址。"""
        if name not in MIYOUSHE_TOOL_NAMES or not isinstance(arguments, dict) or arguments:
            return {'ok': False, 'state': 'invalid_arguments', 'error': '米游社查询不接受账号、UID 或其他参数'}
        admitted = False
        try:
            with self._lock:
                if cancel.is_set():
                    raise MiyousheError('cancelled', '米游社请求已取消')
                summary = self.snapshot(account)
                if not summary['ok'] or name == 'get_miyoushe_account':
                    summary.pop('notes', None)
                    return summary
                if summary['state'] != 'connected':
                    return {'ok': False, 'state': summary['state'], 'error': (
                        '请先在米游社面板选择要绑定的绝区零角色' if summary['state'] == 'role_required'
                        else '当前米游社账号没有绑定绝区零角色，请在米游社 App 检查游戏绑定')}
                cached = self._cache.get(account)
                if not force and cached is not None and time.monotonic() - cached[0] < 60:
                    return {**deepcopy(cached[1]), 'cached': True}
                if account in self._inflight:
                    raise MiyousheError('busy', '当前账号正在查询米游社，请等待本次查询结束')
                epoch = self._epochs.get(account, 0)
                binding = self.store.load(account)
                if binding is None or binding.selected is None:
                    raise MiyousheError('cancelled', '米游社绑定已变化，请重新查询')
                self._inflight.add(account)
                admitted = True
            try:
                data, auth = self._query_notes(account, epoch, binding, cancel)
            except MiyousheError as error:
                with self._lock:
                    if epoch == self._epochs.get(account, 0) and not cancel.is_set():
                        self._cache.pop(account, None)
                        if error.kind == 'expired':
                            self._expired.add(account)
                raise
            with self._lock:
                current = self.store.load(account)
                if (cancel.is_set() or epoch != self._epochs.get(account, 0) or current is None
                        or current.auth != auth or current.selected_uid != binding.selected_uid):
                    raise MiyousheError('cancelled', '米游社绑定已变化或查询已取消，请重新查询')
                result = {'ok': True, 'state': 'connected', 'role': asdict(binding.selected),
                          'source': '米游社绝区零游戏便笺（接口快照）',
                          'observed_at': datetime.now().astimezone().isoformat(), 'cached': False, **data}
                self._cache[account] = (time.monotonic(), deepcopy(result))
                return result
        except MiyousheError as error:
            return {'ok': False, 'state': error.kind, 'error': str(error)}
        except (ValueError, OSError):
            return {'ok': False, 'state': 'error', 'error': '无法读取或更新米游社本地绑定，请检查目录权限；原有凭据不会被清除'}
        finally:
            if admitted:
                with self._lock:
                    self._inflight.discard(account)

    def _query_notes(self, account: int, epoch: int, binding: Binding, cancel: Event) -> tuple[dict[str, Any], Credentials]:
        """设备认证拒绝时只续期并重试一次；成功签发后仍按原账号原子保存。"""
        auth = binding.auth
        for force in (False, True):
            prepared = self.client.prepare_notes_credentials(auth, cancel, force=force)
            with self._lock:
                current = self.store.load(account)
                if (cancel.is_set() or epoch != self._epochs.get(account, 0) or current is None
                        or current.auth != auth or current.selected_uid != binding.selected_uid):
                    raise MiyousheError('cancelled', '米游社绑定已变化或查询已取消，请重新查询')
                if prepared != auth:
                    self.store.save(account, prepared, current.roles, current.selected_uid)
            auth = prepared
            try:
                return self.client.notes(auth, binding.selected, cancel), auth
            except MiyousheError as error:
                if force or error.kind != 'device_auth':
                    raise
        raise MiyousheError('device_auth', '米游社设备认证未通过，请稍后刷新便笺')
