"""只安装经过清单验证的本产品程序包，不执行上游安装流程。"""

from __future__ import annotations

import hashlib
import json
import shutil
import stat
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path, PurePosixPath
from uuid import uuid4
from zipfile import ZipFile

from one_dragon.utils.file_lock import file_lock

APP_ID = 'RemielleAssistant'
MARKER = '.remielle-install.json'
USER_DIRECTORIES = ('config', 'models', 'plugins', 'plugin_data', 'custom', '.log')
# 产品元数据与辅助代码随版本更新，不属于个人运行配置。
PRODUCT_FILES = {'config/project.yml', 'config/repository.yml', 'config/notice.json', 'config/format.py'}
RESERVED_NAMES = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}


class InstallCancelled(Exception):
    """安装在切换目录之前取消。"""


def _is_link(path: Path) -> bool:
    """兼容项目使用的 Python 3.11，识别 Windows 重解析点。"""
    return path.is_symlink() or (path.exists() and bool(
        getattr(path.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def validate_destination(destination: Path) -> Path:
    """仅接受空目录或本产品已有安装，不跟随目标符号链接。"""
    if any(_is_link(part) for part in (destination, *destination.parents)):
        raise ValueError('安装路径不能是符号链接或目录联接')
    target = destination.resolve()
    if target == Path(target.anchor) or target == Path.home().resolve():
        raise ValueError('请选择独立的应用安装目录')
    if target.exists():
        if not target.is_dir():
            raise ValueError('安装路径必须是目录')
        if any(target.iterdir()):
            try:
                marker = json.loads((target / MARKER).read_text(encoding='utf-8'))
            except (OSError, ValueError) as error:
                raise ValueError('请选择空目录或已安装的蕾米埃尔目录') from error
            if not isinstance(marker, dict) or marker.get('app') != APP_ID:
                raise ValueError('请选择空目录或已安装的蕾米埃尔目录')
    return target


def _safe_member(name: str) -> PurePosixPath:
    if not isinstance(name, str):
        raise ValueError('程序包路径必须是文本')
    path = PurePosixPath(name)
    if (not name or '\\' in name or ':' in name or path.is_absolute()
            or any(part in ('', '.', '..') or part.endswith((' ', '.'))
                   or part.split('.')[0].upper() in RESERVED_NAMES for part in name.split('/'))):
        raise ValueError(f'程序包包含不安全的路径：{name}')
    return path


def _remove_temporary(path: Path, target: Path, prefix: str) -> None:
    """删除前核对绝对目录和专用名称，避免清理到用户路径。"""
    resolved = path.resolve()
    if resolved.parent != target.parent or not resolved.name.startswith(f'.{target.name}-{prefix}-'):
        raise ValueError('安装临时目录路径校验失败')
    if path.exists():
        shutil.rmtree(path)


def _retained_files(target: Path, files: dict, check_cancelled: Callable[[], None]) -> list[tuple[Path, Path]]:
    """升级前确定个人文件的复制清单，先拒绝冲突再写入临时目录。"""
    if not target.exists():
        return []
    previous = {}
    if (target / MARKER).exists():
        previous = json.loads((target / MARKER).read_text(encoding='utf-8'))
    old_files = previous.get('files', [])
    hashes = previous.get('hashes', {})
    if (not isinstance(old_files, list) or any(not isinstance(name, str) for name in old_files)
            or not isinstance(hashes, dict)
            or any(not isinstance(name, str) or not isinstance(value, str) for name, value in hashes.items())):
        raise ValueError('已有安装的文件清单无效，原目录保持完整')
    old_names = {name.casefold() for name in old_files}
    old_hashes = {name.casefold(): value for name, value in hashes.items()}
    new_names = {name.casefold(): name for name in files}
    new_directories = {str(parent).casefold() for name in files for parent in PurePosixPath(name).parents if str(parent) != '.'}
    retained: list[tuple[Path, Path]] = []
    for source in target.rglob('*'):
        check_cancelled()
        if _is_link(source):
            raise ValueError('用户数据路径不能是符号链接或目录联接')
        if not source.is_file():
            continue
        relative = source.relative_to(target)
        name = relative.as_posix().casefold()
        if name == MARKER:
            continue
        user_file = relative.parts[0].casefold() in USER_DIRECTORIES and name not in PRODUCT_FILES
        if name in new_names:
            if user_file:
                # 老安装标记没有摘要时无法证明默认配置未经修改，保守保留。
                if name in old_names and name in old_hashes:
                    with source.open('rb') as stream:
                        if hashlib.file_digest(stream, 'sha256').hexdigest() == old_hashes[name]:
                            continue
            elif name in old_names or name in PRODUCT_FILES:
                continue
            else:
                raise ValueError(f'新增程序文件与个人文件冲突，请先备份并移走：{relative}')
        elif name in old_names and not user_file:
            continue
        if name in new_directories or any(str(parent).casefold() in new_names for parent in PurePosixPath(name).parents):
            raise ValueError(f'新增程序路径与个人文件冲突，请先备份并移走：{relative}')
        retained.append((source, Path(new_names.get(name, relative.as_posix()))))
    return retained


def install_package(archive: Path, manifest: dict, destination: Path,
                    progress: Callable[[int, str], None] | None = None,
                    cancelled: Callable[[], bool] | None = None) -> Path:
    """在目标之外锁住完整安装事务，避免重叠升级丢失个人数据。"""
    target = validate_destination(destination)
    lock_path = target.parent / f'.{target.name.casefold()}-install.lock'
    if _is_link(lock_path):
        raise ValueError('安装锁文件不能是符号链接或目录联接')
    with ExitStack() as stack:
        try:
            stack.enter_context(file_lock(lock_path))
        except TimeoutError as error:
            raise TimeoutError('已有安装器正在处理此目录，请稍后重试') from error
        return _install_package(archive, manifest, target, progress, cancelled)


def _install_package(archive: Path, manifest: dict, destination: Path,
                     progress: Callable[[int, str], None] | None,
                     cancelled: Callable[[], bool] | None) -> Path:
    """持锁后重新校验并准备新目录，切换失败恢复旧目录。"""
    target = validate_destination(destination)
    if (not isinstance(manifest, dict) or manifest.get('app') != APP_ID
            or not isinstance(manifest.get('version'), str) or not manifest['version']
            or not isinstance(manifest.get('files'), dict) or not manifest['files']):
        raise ValueError('程序包清单无效')
    files = manifest['files']
    names = [_safe_member(name) for name in files]
    if len({str(name).casefold() for name in names}) != len(names):
        raise ValueError('程序包路径重复')
    if any(name.parts[0].casefold() == MARKER for name in names):
        raise ValueError('程序包不能覆盖安装标记路径')
    for value in files.values():
        if (not isinstance(value, dict) or type(value.get('size')) is not int or value['size'] < 0
                or not isinstance(value.get('sha256'), str) or len(value['sha256']) != 64
                or any(character not in '0123456789abcdef' for character in value['sha256'])):
            raise ValueError('程序包文件清单无效')
    total = sum(value['size'] for value in files.values())
    if total <= 0:
        raise ValueError('程序包文件大小无效')
    def check_cancelled() -> None:
        """所有准备工作和文件复制前均响应取消。"""
        if cancelled is not None and cancelled():
            raise InstallCancelled('安装已取消，原目录保持完整')

    def report(value: int, message: str) -> None:
        """向宿主报告安装进度。"""
        if progress is not None:
            progress(value, message)

    check_cancelled()
    retained = _retained_files(target, files, check_cancelled)
    retained_size = sum(source.stat().st_size for source, _relative in retained)
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < total * 2 + retained_size:
        raise OSError('安装磁盘空间不足，请预留程序包解压大小的两倍空间及个人配置、模型的复制空间')
    stage = target.parent / f'.{target.name}-install-{uuid4().hex}'
    backup = target.parent / f'.{target.name}-backup-{uuid4().hex}'
    moved_old = False
    committed = False
    try:
        check_cancelled()
        stage.mkdir()
        written = 0
        with ZipFile(archive) as package:
            entries = package.infolist()
            if {entry.filename for entry in entries} != set(files) or len(entries) != len(files):
                raise ValueError('程序包文件与清单不一致')
            for entry in entries:
                check_cancelled()
                relative = _safe_member(entry.filename)
                if stat.S_ISLNK(entry.external_attr >> 16):
                    raise ValueError('程序包路径不能包含符号链接')
                expected = files[entry.filename]
                if entry.file_size != expected['size']:
                    raise ValueError(f'文件大小校验失败：{relative}')
                output = stage.joinpath(*relative.parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with package.open(entry) as source, output.open('wb') as stream:
                    while chunk := source.read(1024 * 1024):
                        check_cancelled()
                        stream.write(chunk)
                        digest.update(chunk)
                        written += len(chunk)
                        report(min(90, int(written * 90 / total)), '正在校验并安装程序文件')
                if digest.hexdigest() != expected['sha256']:
                    raise ValueError(f'文件校验失败：{relative}')
        report(92, '正在保留用户配置和模型')
        for source, relative in retained:
            check_cancelled()
            output = stage / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, output)
        (stage / MARKER).write_text(json.dumps({
            'app': APP_ID, 'version': manifest['version'], 'files': list(files),
            'hashes': {name: value['sha256'] for name, value in files.items()},
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        check_cancelled()
        report(97, '正在完成安装，请稍候')
        if target.exists():
            target.rename(backup)
            moved_old = True
        try:
            stage.rename(target)
        except OSError:
            if moved_old:
                backup.rename(target)
                moved_old = False
            raise
        committed = True
        report(100, '安装完成')
        return target
    finally:
        if stage.exists():
            _remove_temporary(stage, target, 'install')
        if committed and moved_old:
            # 回退副本只在新目录成功就位后清理；文件占用时保留副本供人工处理。
            try:
                _remove_temporary(backup, target, 'backup')
            except OSError:
                report(100, f'安装完成；旧目录备份保留在 {backup}')
