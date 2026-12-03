# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import runpy
root = Path(SPECPATH).parent
app_version = runpy.run_path(str(root / 'src/zzz_od/branding.py'))['APP_VERSION']

a = Analysis(
    [str(root / 'src/zzz_od/installer/setup.py')],
    pathex=[str(root / 'src')],
    binaries=[],
    datas=[
        (str(root / 'deploy/dist/payload.zip'), 'resources/install'),
        (str(root / 'deploy/dist/payload-manifest.json'), 'resources/install'),
        (str(root / 'assets/ui/logo.ico'), 'resources/assets/ui'),
        (str(root / 'assets/ui/remielle/check-light.svg'), 'resources/assets/ui/remielle'),
        (str(root / 'assets/ui/remielle/check-dark.svg'), 'resources/assets/ui/remielle'),
    ],
    hiddenimports=[], hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['numpy', 'scipy', 'onnxruntime', 'cv2', 'qfluentwidgets', 'one_dragon_qt'],
    noarchive=False, optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [], name=f'RemielleAssistant-Setup-{app_version}',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    runtime_tmpdir=None, console=False, disable_windowed_traceback=False,
    uac_admin=False, icon=[str(root / 'assets/ui/logo.ico')],
    version='RemielleAssistant-version.txt',
)
