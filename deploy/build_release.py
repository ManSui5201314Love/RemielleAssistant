"""构建独立发行包与自有安装器，仅从受 Git 跟踪的资源收集内容。"""
from __future__ import annotations

import hashlib
import json
import runpy
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
APP_VERSION: str = runpy.run_path(str(ROOT / 'src/zzz_od/branding.py'))['APP_VERSION']

DEPLOY = ROOT / 'deploy'
DIST = DEPLOY / 'dist'


def run_spec(name: str) -> None:
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', str(DEPLOY / name)], cwd=DEPLOY, check=True)


def write_portable_marker(portable: Path, manifest: dict) -> None:
    """便携包登记同一份默认资源摘要，后续升级不覆盖个人修改。"""
    files = manifest['files']
    marker = {'app': manifest['app'], 'version': manifest['version'],
              'files': list(files), 'hashes': {name: value['sha256'] for name, value in files.items()}}
    (portable / '.remielle-install.json').write_text(json.dumps(marker, ensure_ascii=False, indent=2), encoding='utf-8')


def stage_core(portable: Path) -> None:
    """编译到实际的外置源码目录，先做严格自检，再进入安装器和便携包共用的哈希清单。"""
    target = portable / 'src' / 'remielle_core'
    if not (target / 'vision.py').is_file():
        raise FileNotFoundError('发行目录缺少 Remielle Core 适配层')
    subprocess.run([sys.executable, str(ROOT / 'scripts/build_remielle_core.py'), '--output', str(target)],
                   cwd=ROOT, check=True)
    subprocess.run([sys.executable, '-I', '-c', """
import os, sys
from pathlib import Path
os.environ['REMIELLE_CORE'] = 'native'
sys.path.insert(0, sys.argv[1])
from remielle_core import vision
if Path(vision.native.__file__).resolve().parent != Path(sys.argv[1]).resolve() / 'remielle_core':
    raise RuntimeError('wrong core location')
print(vision.self_check())
""", str(target.parent.resolve())], check=True)


def main() -> None:
    run_spec('RemielleAssistant.spec')
    portable = DIST / 'RemielleAssistant'
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode('utf-8').split('\0')
    prefixes = ('src/', 'assets/', 'config/')
    extra = {'pyproject.toml', 'uv.toml', 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'README.md',
             'docs/USER_GUIDE.md', 'docs/ACKNOWLEDGEMENTS.md', 'deploy/verify_release.ps1'}
    for name in sorted(set(tracked) | extra):
        if name and (name.startswith(prefixes) or name in extra):
            source = ROOT / name
            if source.is_file():
                target = portable / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    # 发行版必须从本次源码编译，不采集开发机里残留的 pyd。
    stage_core(portable)
    files = {}
    with ZipFile(DIST / 'payload.zip', 'w', ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(portable.rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts:
                name = path.relative_to(portable).as_posix()
                if name.endswith(('.pyc', '.pyo')) or name == '.remielle-install.json':
                    continue
                with path.open('rb') as stream:
                    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                files[name] = {'size': path.stat().st_size, 'sha256': digest}
                archive.write(path, name)
    manifest = {'app': 'RemielleAssistant', 'version': APP_VERSION, 'files': files}
    (DIST / 'payload-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    # 标记只放入便携分发包，不作为安装载荷覆盖目标目录的标记。
    write_portable_marker(portable, manifest)
    with ZipFile(DIST / f'RemielleAssistant-{APP_VERSION}-Windows-x64.zip', 'w', ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(portable.rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and not path.name.endswith(('.pyc', '.pyo')):
                archive.write(path, 'RemielleAssistant/' + path.relative_to(portable).as_posix())
    run_spec('RemielleAssistant-Installer.spec')
    artifacts = [DIST / f'RemielleAssistant-{APP_VERSION}-Windows-x64.zip', DIST / f'RemielleAssistant-Setup-{APP_VERSION}.exe']
    checksums = []
    for path in artifacts:
        with path.open('rb') as stream:
            checksums.append(f'{hashlib.file_digest(stream, "sha256").hexdigest()}  {path.name}')
    (DIST / 'SHA256SUMS.txt').write_text('\n'.join(checksums) + '\n', encoding='utf-8')
    print(json.dumps({'artifacts': [str(path) for path in artifacts], 'payload_files': len(files)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
