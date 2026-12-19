"""按小助手账号隔离的 DPAPI 登录凭据，与角色选择原子保存。"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from one_dragon.utils.file_lock import file_lock
from one_dragon.utils.local_storage import atomic_write, protect, unprotect
from zzz_od.miyoushe.models import Credentials, Role


@dataclass(frozen=True, slots=True, repr=False)
class Binding:
    """有效登录和可能尚未选定的角色。"""

    auth: Credentials
    roles: list[Role]
    selected_uid: str

    @property
    def selected(self) -> Role | None:
        return next((role for role in self.roles if role.uid == self.selected_uid), None)


class MiyousheStore:
    """不缓存凭据，不提供明文回退；跨进程写入沿用现有锁。"""

    def __init__(self, root: Path, protect: Callable[[bytes], bytes] = protect,
                 unprotect: Callable[[bytes], bytes] = unprotect) -> None:
        self.root: Path = root
        self._protect: Callable[[bytes], bytes] = protect
        self._unprotect: Callable[[bytes], bytes] = unprotect

    def _path(self, account: int) -> Path:
        if type(account) is not int or account < 0:
            raise ValueError('米游社本地账号编号无效')
        return self.root / f'{account:02d}.bin'

    def revision(self, account: int) -> tuple[int, int, int] | None:
        """绑定按文件原子替换。首页只检查文件是否变化，不读取或缓存凭据。"""
        try:
            stat = self._path(account).stat()
        except FileNotFoundError:
            return None
        return stat.st_ino, stat.st_mtime_ns, stat.st_size

    def load(self, account: int) -> Binding | None:
        path = self._path(account)
        if not path.exists():
            return None
        try:
            if path.stat().st_size > 100_000:
                raise ValueError('size')
            data = json.loads(self._unprotect(path.read_bytes()))
            if data['version'] != 1 or not isinstance(data['roles'], list) or len(data['roles']) > 30:
                raise ValueError('schema')
            auth = Credentials(**data['auth'])
            roles = [Role(**item) for item in data['roles']]
            uid = data['selected_uid']
            if not isinstance(uid, str) or (uid and uid not in {role.uid for role in roles}):
                raise ValueError('selection')
            return Binding(auth, roles, uid)
        except Exception:
            raise ValueError('米游社本地绑定无法解密或格式无效，请重新扫码或退出登录') from None

    def save(self, account: int, auth: Credentials, roles: list[Role], selected_uid: str) -> None:
        path = self._path(account)
        if len(roles) > 30 or (selected_uid and selected_uid not in {role.uid for role in roles}):
            raise ValueError('米游社角色选择无效')
        data = {'version': 1, 'auth': asdict(auth), 'roles': [asdict(role) for role in roles], 'selected_uid': selected_uid}
        try:
            encoded = self._protect(json.dumps(data, ensure_ascii=False, allow_nan=False).encode())
            with file_lock(path.with_suffix('.lock')):
                atomic_write(path, encoded)
        except Exception:
            raise ValueError('米游社登录凭据加密或保存失败，请检查目录权限') from None

    def delete(self, account: int) -> None:
        path = self._path(account)
        with file_lock(path.with_suffix('.lock')):
            path.unlink(missing_ok=True)
