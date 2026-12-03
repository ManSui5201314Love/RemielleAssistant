"""便携包的构建标记与安装升级使用同一份资源摘要。"""
import hashlib
import json
import runpy
from pathlib import Path
from zipfile import ZipFile

from zzz_od.installer.package_installer import install_package


def test_portable_build_marker_supports_preserving_modified_config(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    builder = runpy.run_path(str(root / 'deploy/build_release.py'))
    target = tmp_path / 'portable'
    (target / 'config').mkdir(parents=True)
    old = {'RemielleAssistant.exe': b'old', 'config/default.yml': b'default'}
    files = {name: {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()} for name, data in old.items()}
    for name, data in old.items():
        (target / name).write_bytes(data)
    builder['write_portable_marker'](target, {'app': 'RemielleAssistant', 'version': '0.30.0', 'files': files})
    (target / 'config/default.yml').write_bytes(b'personal settings')
    updated = {'RemielleAssistant.exe': b'new', 'config/default.yml': b'new default'}
    manifest = {'app': 'RemielleAssistant', 'version': '0.30.1', 'files': {
        name: {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()} for name, data in updated.items()}}
    archive = tmp_path / 'new.zip'
    with ZipFile(archive, 'w') as stream:
        for name, data in updated.items():
            stream.writestr(name, data)

    install_package(archive, manifest, target)

    assert (target / 'RemielleAssistant.exe').read_bytes() == b'new'
    assert (target / 'config/default.yml').read_bytes() == b'personal settings'
    marker = json.loads((target / '.remielle-install.json').read_text(encoding='utf-8'))
    assert marker['version'] == '0.30.1'
    assert marker['hashes']['config/default.yml'] == hashlib.sha256(b'new default').hexdigest()
