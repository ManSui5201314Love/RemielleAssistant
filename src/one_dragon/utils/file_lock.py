"""有界的跨进程文件锁；锁文件保持原位，避免删除后产生两个锁对象。"""
from __future__ import annotations

import errno
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

if os.name == 'nt':
    import msvcrt
else:
    import fcntl


@contextmanager
def file_lock(path: Path, timeout: float = 2.0) -> Iterator[None]:
    """取得操作系统排他锁，超时抛错，退出或进程终止时释放。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as stream:
        if stream.seek(0, os.SEEK_END) == 0:
            stream.write(b'\0')
            stream.flush()
        acquired = False
        deadline = time.monotonic() + timeout
        try:
            while not acquired:
                stream.seek(0)
                try:
                    if os.name == 'nt':
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                except OSError as exc:
                    if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                        raise
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError('文件正被其他进程写入，请稍后重试') from exc
                    # 等待的是操作系统锁状态，时间仅用于限制重试频率。
                    time.sleep(min(0.02, remaining))
            yield
        finally:
            if acquired:
                stream.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
