from pathlib import Path
from types import SimpleNamespace

import pytest

from one_dragon.envs.update_service import UpdateService


def _create_service() -> UpdateService:
    project_config = SimpleNamespace(project_name='TestProject')
    env_config = SimpleNamespace(repo_config=SimpleNamespace())
    git_service = SimpleNamespace()
    return UpdateService(project_config, env_config, git_service)


def test_runtime_dir_rename_retries_after_releasing_handles(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    service = _create_service()
    source = tmp_path / '.runtime'
    target = tmp_path / '.runtime.bak'
    source.mkdir()
    calls = {'rename': 0, 'released': 0}
    original_rename = Path.rename

    def rename_once(path: Path, destination: Path) -> Path:
        if path == source:
            calls['rename'] += 1
            if calls['rename'] == 1:
                raise OSError('directory is locked')
        return original_rename(path, destination)

    def release_handles() -> None:
        calls['released'] += 1

    monkeypatch.setattr(Path, 'rename', rename_once)
    monkeypatch.setattr(service, '_release_runtime_dir_handles', release_handles)
    monkeypatch.setattr('one_dragon.envs.update_service.time.sleep', lambda _seconds: None)

    service._rename_runtime_dir(source, target)

    assert calls == {'rename': 2, 'released': 1}
    assert target.is_dir()
    assert not source.exists()


def test_legacy_runtime_success_keeps_current_runtime_and_cleans_backup(monkeypatch, tmp_path):
    monkeypatch.setattr('one_dragon.envs.update_service.os_utils.get_work_dir', lambda: str(tmp_path))
    (tmp_path / 'OneDragon-RuntimeLauncher.exe').write_bytes(b'installed launcher')
    runtime = tmp_path / '.runtime'
    runtime.mkdir()
    (runtime / 'version.txt').write_text('current')
    previous = tmp_path / '.runtime.bak'
    previous.mkdir()
    (previous / 'version.txt').write_text('previous')

    _create_service().restore_interrupted_launcher_update()

    assert (runtime / 'version.txt').read_text() == 'current'
    assert not previous.exists()
    assert UpdateService.is_launcher_installed('runtime')


def test_legacy_interrupted_runtime_restores_exe_and_environment(monkeypatch, tmp_path):
    monkeypatch.setattr('one_dragon.envs.update_service.os_utils.get_work_dir', lambda: str(tmp_path))
    (tmp_path / 'OneDragon-RuntimeLauncher.bak.exe').write_bytes(b'original launcher')
    previous = tmp_path / '.runtime.bak'
    previous.mkdir()
    (previous / 'version.txt').write_text('original')

    _create_service().restore_interrupted_launcher_update()

    assert (tmp_path / 'OneDragon-RuntimeLauncher.exe').read_bytes() == b'original launcher'
    assert (tmp_path / '.runtime' / 'version.txt').read_text() == 'original'
    assert not previous.exists()


def test_launcher_asset_prefix_uses_new_brand_without_changing_environment_name(monkeypatch, tmp_path):
    from unittest.mock import Mock

    monkeypatch.setattr('one_dragon.envs.update_service.os_utils.get_work_dir', lambda: str(tmp_path))
    project = SimpleNamespace(
        project_name='ZenlessZoneZero-OneDragon', launcher_asset_prefix='RemielleAssistant',
    )
    repo = Mock()
    repo.get_resource_asset_urls.return_value = {'github': 'https://example.test/launcher.zip'}
    service = UpdateService(project, SimpleNamespace(repo_config=repo), SimpleNamespace())

    param = service.get_launcher_download_param('runtime')

    repo.get_resource_asset_urls.assert_called_once_with('main', '', 'RemielleAssistant-RuntimeLauncher.zip')
    assert param.save_file_name == 'RemielleAssistant-RuntimeLauncher.zip'
    assert param.check_existed_list == [str(tmp_path / 'RemielleAssistant-RuntimeLauncher.exe')]
