"""只消费本仓正式发布元数据，并验证升级文件；全程离线。"""
from __future__ import annotations

import copy
import hashlib
import json
from threading import Event
from unittest.mock import Mock

import pytest
import requests

from zzz_od import update_service as updates


@pytest.fixture
def metadata():
    content = b'verified installer'
    name = 'RemielleAssistant-Setup-0.31.0.exe'
    return {
        'tag_name': 'v0.31.0', 'draft': False, 'prerelease': False,
        'name': '蕾米埃尔小助手 0.31.0', 'body': '这次，我为你准备了新的相伴方式。',
        'html_url': f'{updates.REPOSITORY}/releases/tag/v0.31.0',
        'published_at': '2026-12-03T00:00:00Z',
        'assets': [{'name': name, 'size': len(content),
                    'digest': f'sha256:{hashlib.sha256(content).hexdigest()}',
                    'browser_download_url': f'{updates.REPOSITORY}/releases/download/v0.31.0/{name}'}],
    }


def test_versions_use_numeric_order_and_never_offer_downgrades():
    assert updates.is_newer('0.30.10', '0.30.9')
    assert updates.is_newer('1.0.0', '0.99.99')
    assert not updates.is_newer('0.30.0', '0.30.0')
    assert not updates.is_newer('0.29.0', '0.30.0')
    for value in ('main', '1.2', '0.30.1-beta', '../0.30.0', '1.2.3.4'):
        with pytest.raises(ValueError):
            updates.version_tuple(value)


def test_parse_keeps_remielle_notes_and_trusted_asset(metadata):
    release = updates.parse_release(metadata)
    assert release.version == '0.31.0'
    assert release.notes == metadata['body']
    assert release.installer.sha256 == metadata['assets'][0]['digest'][7:]


@pytest.mark.parametrize('mutation', [
    {'draft': True}, {'prerelease': True}, {'tag_name': 'main'},
    {'html_url': 'https://example.com/fake'}, {'assets': 'not a list'},
])
def test_rejects_invalid_release(metadata, mutation):
    metadata.update(mutation)
    with pytest.raises(updates.UpdateError):
        updates.parse_release(metadata)


@pytest.mark.parametrize('mutation', [
    {'digest': None}, {'digest': 'sha256:bad'}, {'size': True},
    {'size': 0}, {'browser_download_url': 'http://github.com/insecure.exe'},
    {'browser_download_url': 'https://github.com/another/repo/releases/download/v0.31.0/fake.exe'},
])
def test_unverified_or_foreign_installer_is_not_executable(metadata, mutation):
    metadata['assets'][0].update(mutation)
    release = updates.parse_release(metadata)
    assert release.installer is None
    assert release.version == '0.31.0'  # 仍能展示说明与本仓发行页。


def test_duplicate_installer_assets_are_rejected(metadata):
    metadata['assets'].append(copy.deepcopy(metadata['assets'][0]))
    with pytest.raises(updates.UpdateError):
        updates.parse_release(metadata)


def test_fetch_is_bounded_cancellable_and_uses_only_public_repository(metadata, monkeypatch):
    response = Mock(status_code=200)
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.iter_content.return_value = [json.dumps(metadata).encode()]
    get = Mock(return_value=response)
    monkeypatch.setattr(updates.requests, 'get', get)
    service = updates.UpdateService(proxy='http://127.0.0.1:9999')
    assert service.fetch_latest().version == '0.31.0'
    args, options = get.call_args
    assert args == (updates.LATEST_RELEASE_API,)
    assert options['timeout'] == (5, 8)
    assert 'Authorization' not in options['headers']
    cancel = Event()
    cancel.set()
    with pytest.raises(updates.UpdateCancelled):
        service.fetch_latest(cancel)
    assert get.call_count == 1
    response.iter_content.return_value = [b'x' * (updates.MAX_METADATA_BYTES + 1)]
    with pytest.raises(updates.UpdateError, match='过大'):
        service.fetch_latest()


def test_network_failure_does_not_become_up_to_date(monkeypatch):
    monkeypatch.setattr(updates.requests, 'get', Mock(side_effect=requests.Timeout('offline')))
    with pytest.raises(updates.UpdateError, match='网络'):
        updates.UpdateService().fetch_latest()


def test_download_requires_hash_and_rechecks_cached_installer(metadata, tmp_path, monkeypatch):
    release = updates.parse_release(metadata)
    downloader = Mock()
    monkeypatch.setattr(updates, 'download_file', downloader)
    content = b'verified installer'
    cached = tmp_path / release.installer.name
    cached.write_bytes(content)
    assert updates.UpdateService().download(release, tmp_path, {}) == cached
    downloader.assert_not_called()
    cached.write_bytes(b'modified installer')
    with pytest.raises(updates.UpdateError, match='校验'):
        updates.verify_installer(release.installer, cached)
    downloader.return_value = False
    with pytest.raises(updates.UpdateError):
        updates.UpdateService().download(release, tmp_path, {})
    assert downloader.call_args.kwargs['expected_sha256'] == release.installer.sha256
    assert downloader.call_args.kwargs['expected_size'] == len(content)


def test_download_cancellation_never_returns_an_executable(metadata, tmp_path, monkeypatch):
    downloader = Mock()
    monkeypatch.setattr(updates, 'download_file', downloader)
    with pytest.raises(updates.UpdateCancelled):
        updates.UpdateService().download(updates.parse_release(metadata), tmp_path, {'signal': 'cancel'})
    downloader.assert_not_called()


def test_upgrade_command_requires_install_marker_and_revalidates_download(metadata, tmp_path):
    release = updates.parse_release(metadata)
    cached = tmp_path / release.installer.name
    cached.write_bytes(b'verified installer')
    target = tmp_path / 'installed'
    target.mkdir()
    with pytest.raises(updates.UpdateError, match='安装目录'):
        updates.installer_command(release, cached, target, 123)
    (target / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant'}))
    command = updates.installer_command(release, cached, target, 123)
    assert command == [str(cached), '--upgrade-target', str(target), '--wait-for-pid', '123']
    cached.write_bytes(b'tampered')
    with pytest.raises(updates.UpdateError, match='校验'):
        updates.installer_command(release, cached, target, 123)


def test_remielle_core_upgrade_order_from_published_versions():
    sequence = ['0.8.9', '0.10.0', '0.25.0', '0.30.2', '0.32.0', '0.33.0', '0.34.0', '0.89.0', '0.90.0', '0.90.1', '0.91.0', '1.0.0']
    for i, current in enumerate(sequence):
        for j, remote in enumerate(sequence):
            assert updates.is_newer(remote, current) is (j > i)
    assert not updates.is_newer('0.33.0')
    assert updates.is_newer('0.90.0', '0.33.0')
    assert not updates.is_newer('0.90.0')
    assert updates.is_newer('0.90.1')
    assert updates.version_tuple('0.90.0') == (0, 90, 0)
