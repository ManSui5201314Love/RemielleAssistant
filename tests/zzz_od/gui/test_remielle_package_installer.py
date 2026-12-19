"""验证独立安装流程，不调用旧安装器或真实用户目录。"""
import hashlib
import json
import multiprocessing
from multiprocessing.connection import Connection
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from zzz_od.installer import package_installer
from zzz_od.installer.package_installer import InstallCancelled, install_package


def package(tmp_path: Path, files: dict[str, bytes]) -> tuple[Path, dict]:
    archive = tmp_path / 'payload.zip'
    with ZipFile(archive, 'w') as stream:
        for name, content in files.items():
            stream.writestr(name, content)
    manifest = {'app': 'RemielleAssistant', 'version': '0.25.0', 'files': {
        name: {'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)}
        for name, content in files.items()}}
    return archive, manifest


def test_fresh_install_validates_and_records_own_marker(tmp_path):
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'exe', 'config/project.yml': b'new'})
    target = tmp_path / '中文安装目录'
    progress = []
    install_package(archive, manifest, target, lambda value, message: progress.append(value))
    assert (target / 'RemielleAssistant.exe').read_bytes() == b'exe'
    assert json.loads((target / '.remielle-install.json').read_text())['version'] == '0.25.0'
    assert progress[-1] == 100


def test_upgrade_keeps_user_data_and_replaces_shipped_config(tmp_path):
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new', 'config/project.yml': b'new'})
    target = tmp_path / 'app'
    (target / 'config').mkdir(parents=True)
    (target / 'config/project.yml').write_bytes(b'old')
    (target / 'config/custom.yml').write_bytes(b'user theme')
    (target / 'my-note.txt').write_bytes(b'personal')
    (target / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant'}))
    install_package(archive, manifest, target)
    assert (target / 'config/project.yml').read_bytes() == b'new'
    assert (target / 'config/custom.yml').read_bytes() == b'user theme'
    assert (target / 'my-note.txt').read_bytes() == b'personal'


@pytest.mark.parametrize('value', [{'size': -1, 'sha256': '0' * 64},
                                  {'size': '3', 'sha256': '0' * 64},
                                  {'size': 3, 'sha256': 'invalid'}, None])
def test_malformed_manifest_is_rejected_before_writing(tmp_path, value):
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new'})
    manifest['files']['RemielleAssistant.exe'] = value
    with pytest.raises(ValueError, match='清单'):
        install_package(archive, manifest, tmp_path / 'app')
    assert not (tmp_path / 'app').exists()


def test_corrupt_payload_does_not_touch_installed_files(tmp_path):
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new'})
    manifest['files']['RemielleAssistant.exe']['sha256'] = '0' * 64
    target = tmp_path / 'app'
    target.mkdir()
    (target / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant'}))
    (target / 'old.txt').write_text('preserved')
    with pytest.raises(ValueError, match='校验'):
        install_package(archive, manifest, target)
    assert (target / 'old.txt').read_text() == 'preserved'
    assert not list(tmp_path.glob('.app-install-*'))


def test_unrelated_directory_is_never_overwritten(tmp_path):
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new'})
    target = tmp_path / 'unrelated'
    target.mkdir()
    (target / 'document.txt').write_text('keep')
    with pytest.raises(ValueError, match='空目录'):
        install_package(archive, manifest, target)
    assert (target / 'document.txt').read_text() == 'keep'


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'C:/escape', 'config/../../escape', 'file:stream', 'config/CON'])
def test_unsafe_archive_paths_are_rejected(tmp_path, name):
    archive, manifest = package(tmp_path, {name: b'bad'})
    with pytest.raises(ValueError, match='路径'):
        install_package(archive, manifest, tmp_path / 'app')
    assert not (tmp_path / 'escape').exists()


def test_cancel_before_commit_leaves_destination_untouched(tmp_path):
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new'})
    with pytest.raises(InstallCancelled):
        install_package(archive, manifest, tmp_path / 'app', cancelled=lambda: True)
    assert not (tmp_path / 'app').exists()


def test_failed_directory_switch_rolls_back(tmp_path, monkeypatch):
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new'})
    target = tmp_path / 'app'
    target.mkdir()
    (target / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant'}))
    (target / 'old.txt').write_text('preserved')
    rename = Path.rename
    def fail_stage(path, destination):
        if path.name.startswith('.app-install-'):
            raise PermissionError('模拟文件占用')
        return rename(path, destination)
    monkeypatch.setattr(Path, 'rename', fail_stage)
    with pytest.raises(PermissionError):
        install_package(archive, manifest, target)
    assert (target / 'old.txt').read_text() == 'preserved'


def test_upgrade_keeps_user_config_when_new_package_adds_same_path(tmp_path: Path) -> None:
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new', 'config/schedule.yml': b'package default'})
    target = tmp_path / 'app'
    (target / 'config').mkdir(parents=True)
    (target / 'config/schedule.yml').write_bytes(b'personal schedule')
    (target / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant', 'files': []}))

    install_package(archive, manifest, target)

    assert (target / 'config/schedule.yml').read_bytes() == b'personal schedule'


def test_upgrade_preserves_modified_default_but_updates_untouched_default(tmp_path: Path) -> None:
    target = tmp_path / 'app'
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'old', 'config/example.sample.yml': b'default'})
    install_package(archive, manifest, target)
    (target / 'config/example.sample.yml').write_bytes(b'my custom changes')
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new', 'config/example.sample.yml': b'updated'})

    install_package(archive, manifest, target)

    assert (target / 'RemielleAssistant.exe').read_bytes() == b'new'
    assert (target / 'config/example.sample.yml').read_bytes() == b'my custom changes'
    untouched = tmp_path / 'untouched'
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'old', 'config/example.sample.yml': b'default'})
    install_package(archive, manifest, untouched)
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new', 'config/example.sample.yml': b'updated'})
    install_package(archive, manifest, untouched)
    assert (untouched / 'config/example.sample.yml').read_bytes() == b'updated'


def test_upgrade_rejects_untracked_file_collision_before_writing(tmp_path: Path) -> None:
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new', 'personal.txt': b'new program file'})
    target = tmp_path / 'app'
    target.mkdir()
    (target / 'personal.txt').write_bytes(b'my notes')
    (target / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant', 'files': []}))

    with pytest.raises(ValueError, match='冲突'):
        install_package(archive, manifest, target)

    assert (target / 'personal.txt').read_bytes() == b'my notes'
    assert not list(tmp_path.glob('.app-install-*'))


def test_space_check_includes_retained_models_before_extracting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new'})
    target = tmp_path / 'app'
    (target / 'models').mkdir(parents=True)
    (target / 'models/model.onnx').write_bytes(b'model data' * 20)
    (target / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant', 'files': []}))
    monkeypatch.setattr(package_installer.shutil, 'disk_usage', lambda _path: SimpleNamespace(free=100))

    with pytest.raises(OSError, match='空间不足'):
        install_package(archive, manifest, target)

    assert (target / 'models/model.onnx').read_bytes() == b'model data' * 20
    assert not (target / 'RemielleAssistant.exe').exists()
    assert not list(tmp_path.glob('.app-install-*'))


def test_upgrade_handles_case_insensitive_personal_config_collision(tmp_path: Path) -> None:
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new', 'config/schedule.yml': b'package default'})
    target = tmp_path / 'app'
    (target / 'config').mkdir(parents=True)
    (target / 'config/Schedule.yml').write_bytes(b'my schedule')
    (target / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant', 'files': []}))

    install_package(archive, manifest, target)

    assert (target / 'config/schedule.yml').read_bytes() == b'my schedule'


def _install_until_copy(archive: str, manifest: dict, target: str, connection: Connection) -> None:
    """让第一个真实安装进程停在复制个人文件前，制造可控重叠。"""
    def progress(value: int, _message: str) -> None:
        if value == 92:
            connection.send('preparing')
            connection.recv()

    install_package(Path(archive), manifest, Path(target), progress)
    (Path(target) / '.remielle-options.json').write_text('first installation options', encoding='utf-8')
    connection.close()


def test_overlapping_installers_cannot_replace_same_directory(tmp_path: Path) -> None:
    archive, manifest = package(tmp_path, {'RemielleAssistant.exe': b'new'})
    target = tmp_path / 'app'
    target.mkdir()
    (target / 'RemielleAssistant.exe').write_bytes(b'old')
    (target / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant', 'files': ['RemielleAssistant.exe']}))
    (target / 'personal.txt').write_bytes(b'my notes')
    context = multiprocessing.get_context('spawn')
    parent, child = context.Pipe()
    process = context.Process(target=_install_until_copy, args=(str(archive), manifest, str(target), child))
    process.start()
    child.close()
    try:
        assert parent.poll(10), '首个安装进程未进入准备阶段'
        assert parent.recv() == 'preparing'
        with pytest.raises(TimeoutError, match='安装器'):
            install_package(archive, manifest, target)
        assert (target / 'RemielleAssistant.exe').read_bytes() == b'old'
        parent.send('continue')
        process.join(10)
        assert process.exitcode == 0
        assert (target / 'RemielleAssistant.exe').read_bytes() == b'new'
        assert (target / 'personal.txt').read_bytes() == b'my notes'
        assert (target / '.remielle-options.json').read_text(encoding='utf-8') == 'first installation options'
        # 完成后锁可再次使用，并且升级继续保留上一次的安装选项。
        install_package(archive, manifest, target)
        assert (target / '.remielle-options.json').read_text(encoding='utf-8') == 'first installation options'
    finally:
        if process.is_alive():
            process.terminate()
        process.join(10)
        process.close()
        parent.close()
