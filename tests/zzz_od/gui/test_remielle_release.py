"""应用版本与内核版本分开维护，避免首次安装把产品版本当作内核标签。"""
import tomllib
from pathlib import Path

from one_dragon.version import __version__ as kernel_version
from zzz_od.branding import APP_NAME, APP_TITLE, APP_VERSION


def test_product_version_matches_package_without_reusing_kernel_tag():
    root = Path(__file__).resolve().parents[3]
    project = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))
    assert APP_NAME == '蕾米埃尔小助手'
    assert APP_VERSION == project['project']['version'] == '0.33.0'
    assert APP_TITLE == '蕾米埃尔小助手 · 0.33.0'
    lock = tomllib.loads((root / 'uv.lock').read_text(encoding='utf-8'))
    package = next(item for item in lock['package'] if item['name'] == 'remielleassistant')
    assert package['version'] == APP_VERSION
    assert kernel_version == 'v0.0.0'


def test_windows_metadata_matches_product_version():
    import ast
    root = Path(__file__).resolve().parents[3]
    tree = ast.parse((root / 'deploy/RemielleAssistant-version.txt').read_text(encoding='utf-8'))
    fixed = next(node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'FixedFileInfo')
    expected = tuple(int(part) for part in APP_VERSION.split('.')) + (0,)
    assert ast.literal_eval(next(kw.value for kw in fixed.keywords if kw.arg == 'filevers')) == expected
    assert ast.literal_eval(next(kw.value for kw in fixed.keywords if kw.arg == 'prodvers')) == expected
