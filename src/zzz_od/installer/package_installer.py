"""只安装经过清单验证的本产品程序包，不执行上游安装流程。"""

from __future__ import annotations

import hashlib
import json
import shutil
import stat
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from uuid import uuid4
from zipfile import ZipFile

APP_ID = 'RemielleAssistant'
MARKER = '.remielle-install.json'
USER_DIRECTORIES = ('config', 'models', 'plugins', 'plugin_data', 'custom', '.log')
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


def install_package(archive: Path, manifest: dict, destination: Path,
                    progress: Callable[[int, str], None] | None = None,
                    cancelled: Callable[[], bool] | None = None) -> Path:
    """先校验并准备新目录，全部成功后切换；切换失败恢复旧目录。"""
    target = validate_destination(destination)
    if (not isinstance(manifest, dict) or manifest.get('app') != APP_ID
            or not isinstance(manifest.get('version'), str) or not manifest['version']
            or not isinstance(manifest.get('files'), dict) or not manifest['files']):
        raise ValueError('程序包清单无效')
    files = manifest['files']
    names = [_safe_member(name) for name in files]
    if len({str(name).casefold() for name in names}) != len(names):
        raise ValueError('程序包路径重复')
    for value in files.values():
        if (not isinstance(value, dict) or type(value.get('size')) is not int or value['size'] < 0
                or not isinstance(value.get('sha256'), str) or len(value['sha256']) != 64
                or any(character not in '0123456789abcdef' for character in value['sha256'])):
            raise ValueError('程序包文件清单无效')
    total = sum(value['size'] for value in files.values())
    if total <= 0:
        raise ValueError('程序包文件大小无效')
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < total * 2:
        raise OSError('安装磁盘空间不足，请预留程序包解压大小的两倍空间')
    stage = target.parent / f'.{target.name}-install-{uuid4().hex}'
    backup = target.parent / f'.{target.name}-backup-{uuid4().hex}'

    def check_cancelled() -> None:
        if cancelled is not None and cancelled():
            raise InstallCancelled('安装已取消，原目录保持完整')

    def report(value: int, message: str) -> None:
        if progress is not None:
            progress(value, message)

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
        old_files = set()
        if (target / MARKER).exists():
            previous = json.loads((target / MARKER).read_text(encoding='utf-8'))
            old_files = set(previous.get('files', []))
        if target.exists():
            for source in target.rglob('*'):
                check_cancelled()
                if _is_link(source):
                    raise ValueError('用户数据路径不能是符号链接或目录联接')
                if source.is_file():
                    relative = source.relative_to(target)
                    name = relative.as_posix()
                    # 替换程序文件，保留用户数据及安装后自行添加的文件。
                    if name == MARKER or name in files:
                        continue
                    if name in old_files and relative.parts[0] not in USER_DIRECTORIES:
                        continue
                    output = stage / relative
                    output.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, output)
        (stage / MARKER).write_text(json.dumps({
            'app': APP_ID, 'version': manifest['version'], 'files': list(files),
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
