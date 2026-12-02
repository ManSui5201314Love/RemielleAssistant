import os
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from one_dragon.utils.log_utils import log


def find_src_dir(file_path: Path | str) -> Path | None:
    """从文件路径中查找最后一个 'src' 目录

    反向查找路径中最后一个名为 'src' 的目录，返回该目录的完整路径。

    Args:
        file_path: 文件或目录的路径

    Returns:
        Path | None: src 目录路径（含 src 本身），找不到返回 None
    """
    parts = Path(file_path).parts
    try:
        src_index = len(parts) - parts[::-1].index('src') - 1
        return Path(*parts[:src_index + 1])
    except ValueError:
        return None


def _safe_archive_path(name: str) -> PurePosixPath:
    """按 Windows 路径规则校验，拒绝目录穿越和设备名称。"""
    path = PurePosixPath(name)
    reserved = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
    if (not name or '\\' in name or ':' in name or any(ord(char) < 32 for char in name) or path.is_absolute()
            or any(part in ('', '.', '..') or part.endswith((' ', '.'))
                   or part.split('.')[0].upper() in reserved for part in name.rstrip('/').split('/'))):
        raise ValueError(f'压缩包包含不安全路径：{name}')
    return path


def _commit_extracted(stage: Path, target: Path, backup: Path) -> None:
    """提交前保留原文件，写入中断则逆序恢复；回滚失败时保留备份供恢复。"""
    replaced: list[tuple[Path, Path | None]] = []
    try:
        for path in sorted(stage.rglob('*')):
            relative = path.relative_to(stage)
            destination = target / relative
            if path.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            previous: Path | None = None
            if destination.exists():
                previous = backup / relative
                previous.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(destination, previous)
            # 即便 replace 本身失败，恢复该项也必须安全。
            replaced.append((destination, previous))
            os.replace(path, destination)
    except OSError:
        rollback_failed = False
        for destination, previous in reversed(replaced):
            try:
                if previous is None:
                    destination.unlink(missing_ok=True)
                else:
                    os.replace(previous, destination)
            except OSError:
                rollback_failed = True
                log.critical('资源回滚失败，原文件备份保留于 %s', backup, exc_info=True)
        if rollback_failed:
            # 由调用方保留整个临时目录，不能在 finally 清掉唯一备份。
            raise ResourceRollbackError(f'资源回滚失败，备份位于 {backup}') from None
        raise


class ResourceRollbackError(OSError):
    """提交与恢复都失败，临时备份必须保留。"""


def unzip_file(zip_file_path: str, unzip_dir_path: str, required_files: list[str] | None = None) -> bool:
    """
    解压一个压缩包
    :param zip_file_path: 压缩包文件的路径。
    :param unzip_dir_path: 解压位置的文件夹
    :return: 是否解压成功
    """
    try:
        original = Path(unzip_dir_path).absolute()
        if any(part.is_symlink() or (part.exists() and getattr(part.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
               for part in (original, *original.parents)):
            raise ValueError('解压目录包含链接或目录联接')
        target = original.resolve()
        with zipfile.ZipFile(zip_file_path, 'r') as zip_ref:
            entries = zip_ref.infolist()
            if len(entries) > 20000 or sum(item.file_size for item in entries) > 4 * 1024 ** 3:
                raise ValueError('压缩包展开大小超过限制')
            seen: set[str] = set()
            for item in entries:
                path = _safe_archive_path(item.orig_filename)
                key = str(path).casefold()
                if key in seen or stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1:
                    raise ValueError(f'压缩包包含重复、链接或加密条目：{item.filename}')
                seen.add(key)
                destination = target / path
                for part in (destination, *destination.parents):
                    if part.is_symlink() or (part.exists() and getattr(part.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                        raise ValueError('解压路径包含链接或目录联接')
            corrupt = zip_ref.testzip()
            if corrupt:
                raise ValueError(f'压缩包 CRC 校验失败：{corrupt}')
            required = [_safe_archive_path(name) for name in (required_files or [])]
            target.parent.mkdir(parents=True, exist_ok=True)
            # 完成全部校验和临时解压后再更新资源，坏包不覆盖旧模型。
            directory = Path(tempfile.mkdtemp(prefix='.extract-', dir=target.parent))
            preserve_backup = False
            try:
                stage = directory / 'stage'
                zip_ref.extractall(stage)
                if any(not (stage / name).is_file() or (stage / name).stat().st_size == 0 for name in required):
                    raise ValueError('压缩包缺少必需资源文件或资源为空')
                _commit_extracted(stage, target, directory / 'backup')
            except ResourceRollbackError:
                preserve_backup = True
                raise
            finally:
                if not preserve_backup:
                    try:
                        shutil.rmtree(directory)
                    except OSError:
                        log.warning('清理临时资源目录失败：%s', directory, exc_info=True)
        return True
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
        log.error('解压失败：%s：%s', zip_file_path, exc, exc_info=True)
        return False
