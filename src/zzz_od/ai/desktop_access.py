"""当前账号的本地操作授权。只有设置页能写入，模型只得到本轮可用的资源编号。"""
from __future__ import annotations

import json
import os
import re
import stat
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import RLock
from uuid import uuid4

from one_dragon.utils.file_lock import file_lock
from one_dragon.utils.local_storage import atomic_write, protect, unprotect

FOLDER_RIGHTS = ('list', 'read', 'create', 'change', 'delete')
PROTECTED_NAMES = re.compile(
    r'(^\.|^~|~\d|[\x00-\x1f<>:"|?*\\/\u202a-\u202e\u2066-\u2069]|[ .]$|'
    r'password|passwd|secret|credential|cookie|api[_-]?key|token|private[_-]?key|密码|密钥|凭证)', re.I)
FORBIDDEN_APPS = frozenset({
    'cmd', 'powershell', 'pwsh', 'regedit', 'wscript', 'cscript', 'mshta', 'rundll32', 'regsvr32',
    'wsl', 'bash', 'python', 'pythonw', 'node', 'wt', 'conhost',
})


def check_name(name: str) -> None:
    if (not name or len(name) > 160 or not name.isprintable() or PROTECTED_NAMES.search(name)
            or Path(name).is_reserved()):
        raise ValueError('不能访问隐藏、敏感或无效名称')


def checked_stat(path: Path, folder: bool) -> os.stat_result:
    info = path.lstat()
    attrs = getattr(info, 'st_file_attributes', 0)
    if (attrs & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_HIDDEN)
            or (not stat.S_ISDIR(info.st_mode) if folder else not stat.S_ISREG(info.st_mode) or info.st_nlink != 1)):
        raise ValueError('拒绝访问链接、设备、隐藏项或类型不符的目标')
    return info


@dataclass(frozen=True, slots=True)
class Grant:
    key: str
    path: str
    rights: tuple[str, ...]
    remember: bool
    automatic: bool
    identity: tuple[int, ...]

    @property
    def program(self) -> bool:
        return self.rights == ('launch',)

    def check_identity(self) -> None:
        info = checked_stat(Path(self.path), not self.program)
        current = (info.st_dev, info.st_ino)
        if self.program:
            current += (info.st_size, info.st_mtime_ns)
        if current != self.identity or Path(self.path).resolve(strict=True) != Path(self.path):
            raise ValueError('授权目标已移动或被替换，请重新选择')


class DesktopAccess:
    """持久权限按账号用 DPAPI 保存。临时授权只在本次对话中有效。"""

    def __init__(self, config: Path, install: Path) -> None:
        self.directory = config / 'ai' / 'permissions'
        self.private = (config.resolve(), install.resolve())
        self._temporary: dict[int, tuple[Grant, ...]] = {}
        self._lock = RLock()

    def protect_path(self, path: Path, *, app: bool = False) -> None:
        home = Path.home()
        reserved = self.private + (home / 'AppData', home / '.ssh', home / '.codex')
        if not app:
            reserved += tuple(Path(os.environ[key]) for key in
                              ('SystemRoot', 'ProgramFiles', 'ProgramFiles(x86)', 'ProgramData') if os.getenv(key))
        if (path == home or path == Path(path.anchor) or path in home.parents
                or any(path.is_relative_to(base) for base in reserved)):
            raise ValueError('请选择具体的普通文件夹或应用，不能授权整个磁盘、用户目录或受保护目录')

    def grant(self, path: Path, rights: tuple[str, ...], *, remember: bool = False,
              automatic: bool = False) -> Grant:
        """仅由本机文件选择器传入路径。再次授权生成新编号，使旧的确认失效。"""
        program = rights == ('launch',)
        if not program and (not rights or not set(rights).issubset(FOLDER_RIGHTS)):
            raise ValueError('请至少选择一项权限')
        if (not path.is_absolute() or str(path).startswith(('\\\\', '//')) or '..' in path.parts
                or path.resolve(strict=True) != path or len(str(path)) > 220):
            raise ValueError('请选择本地真实路径，不支持共享位置或目录链接')
        if os.name == 'nt':
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3:
                raise ValueError('只允许本机固定磁盘')
        for part in path.parts[1:]:
            check_name(part)
        self.protect_path(path, app=program)
        if program and (path.suffix.lower() != '.exe' or path.stem.lower() in FORBIDDEN_APPS):
            raise ValueError('请选择可以直接启动的应用程序')
        info = checked_stat(path, not program)
        identity = (info.st_dev, info.st_ino)
        if program:
            identity += (info.st_size, info.st_mtime_ns)
        return Grant(uuid4().hex[:12], str(path), rights, remember, automatic, identity)

    def _file(self, account: int) -> Path:
        if type(account) is not int or account < 0:
            raise ValueError('无效账号')
        return self.directory / f'{account}.bin'

    def _load(self, account: int) -> tuple[Grant, ...]:
        target = self._file(account)
        if not target.exists():
            return ()
        try:
            if target.stat().st_size > 131072:
                raise ValueError()
            document = json.loads(unprotect(target.read_bytes()))
            if document['version'] != 1 or document['account'] != account or len(document['rules']) > 24:
                raise ValueError()
            items = []
            for data in document['rules']:
                data['identity'] = tuple(data['identity'])
                data['rights'] = tuple(data['rights'])
                grant = Grant(**data)
                if (not re.fullmatch('[a-f0-9]{12}', grant.key) or not Path(grant.path).is_absolute()
                        or not grant.rights or not grant.remember or type(grant.automatic) is not bool
                        or not grant.program and not set(grant.rights).issubset(FOLDER_RIGHTS)):
                    raise ValueError()
                items.append(grant)
            return tuple(items)
        except Exception as error:
            raise ValueError('无法验证电脑权限，已停用。可在电脑权限中清空后重新授权。') from error

    def snapshot(self, account: int) -> tuple[Grant, ...]:
        with self._lock:
            return self._load(account) + self._temporary.get(account, ())

    def save(self, account: int, previous: tuple[Grant, ...], rules: tuple[Grant, ...]) -> None:
        if len(rules) > 24 or len({Path(r.path) for r in rules}) != len(rules):
            raise ValueError('同一位置只能授权一次，最多 24 个位置')
        target = self._file(account)
        with self._lock, file_lock(target.with_suffix('.lock')):
            if previous != self.snapshot(account):
                raise ValueError('授权状态已经改变，请重新打开设置')
            saved = [asdict(rule) for rule in rules if rule.remember]
            if saved:
                payload = json.dumps({'version': 1, 'account': account, 'rules': saved}).encode()
                try:
                    encrypted = protect(payload)
                except Exception as error:
                    raise ValueError('Windows 无法加密授权，设置未保存') from error
                atomic_write(target, encrypted)
            else:
                target.unlink(missing_ok=True)
            self._temporary[account] = tuple(r for r in rules if not r.remember)

    def end_session(self, account: int) -> None:
        with self._lock:
            self._temporary.pop(account, None)

    def clear(self, account: int) -> None:
        target = self._file(account)
        with self._lock:
            if target.parent.exists():
                with file_lock(target.with_suffix('.lock')):
                    target.unlink(missing_ok=True)
            self.end_session(account)
