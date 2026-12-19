"""本地文件原子替换与 Windows 当前用户凭据保护，不依赖业务或 Qt。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path


def atomic_write(path: Path, content: bytes, *, overwrite: bool = True) -> None:
    """完整落盘后再发布。仅新建模式要求已有父目录，且并发同名文件优先。"""
    if overwrite:
        path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f'.{path.name}.', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary, path)
        elif os.name == 'nt':
            os.rename(temporary, path)  # Windows 拒绝替换存在的目标。
        else:
            os.link(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def protect(content: bytes) -> bytes:
    """Windows 当前用户 DPAPI；不提供明文回退。"""
    import win32crypt
    return win32crypt.CryptProtectData(content, 'RemielleAssistant credentials', None, None, None, 1)


def unprotect(content: bytes) -> bytes:
    """既有 DPAPI 文件不依赖描述标签，旧密钥无需迁移。"""
    import win32crypt
    return win32crypt.CryptUnprotectData(content, None, None, None, 1)[1]
