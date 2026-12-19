"""发行校验脚本离线行为：不访问网络、不执行 exe。"""
import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest


@pytest.mark.parametrize('case', ['valid', 'wrong_digest', 'missing_digest', 'wrong_repo'])
def test_release_verifier_offline(tmp_path: Path, case: str):
    shell = shutil.which('pwsh') or shutil.which('powershell')
    if shell is None:
        pytest.skip('需要 Windows CI 提供的 PowerShell')
    asset = tmp_path / 'fixture.zip'
    with zipfile.ZipFile(asset, 'w') as archive:
        archive.writestr('fixture.txt', 'offline')
    item = {'name': asset.name, 'size': asset.stat().st_size,
                'digest': 'sha256:' + hashlib.sha256(asset.read_bytes()).hexdigest(),
                'browser_download_url': 'https://github.com/ManSui5201314Love/RemielleAssistant/releases/download/v0.30.0/fixture.zip'}
    if case == 'wrong_digest':
        item['digest'] = 'sha256:' + '0' * 64
    elif case == 'missing_digest':
        del item['digest']
    elif case == 'wrong_repo':
        item['browser_download_url'] = item['browser_download_url'].replace('ManSui5201314Love', 'attacker')
    metadata = tmp_path / 'metadata.json'
    metadata.write_text(json.dumps({'tag_name': 'v0.30.0', 'draft': False, 'assets': [item]}), encoding='utf-8')
    verifier = Path(__file__).resolve().parents[2] / 'deploy/verify_release.ps1'
    harness = tmp_path / 'mock.ps1'
    harness.write_text('''param($Verifier, $Asset, $Metadata)
$ErrorActionPreference = 'Stop'
$global:ReleaseVerifierFixture = Get-Content -LiteralPath $Metadata -Raw | ConvertFrom-Json
function Invoke-RestMethod {
 param($Uri, $Headers)
 if ($Uri -cne 'https://api.github.com/repos/ManSui5201314Love/RemielleAssistant/releases/tags/v0.30.0') { throw 'Unexpected API endpoint' }
 return $global:ReleaseVerifierFixture
}
try {
 $result = & $Verifier -File $Asset -Tag v0.30.0
 if (-not $result.Verified) { throw 'Missing verified result' }
 Write-Output 'OFFLINE_VERIFIED'
} catch { Write-Output $_.Exception.Message; exit 1 }
''', encoding='utf-8-sig')
    result = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-File', str(harness), str(verifier), str(asset), str(metadata)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert (result.returncode == 0) == (case == 'valid'), result.stdout + result.stderr
    assert ('OFFLINE_VERIFIED' in result.stdout) == (case == 'valid')
