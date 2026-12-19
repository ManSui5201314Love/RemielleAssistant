"""Exercise name allocation without importing game controllers or loading models."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('relative', [
    'src/zzz_od/hollow_zero/hollow_zero_challenge_config.py',
    'src/zzz_od/application/hollow_zero/lost_void/lost_void_challenge_config.py',
])
def test_name_allocator_skips_non_numeric_names_but_surfaces_io_error(relative):
    tree = ast.parse((ROOT / relative).read_text(encoding='utf-8'))
    method = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.endswith('challenge_new_name'))
    listdir = Mock(return_value=['自定义-bad.yml', '自定义-02.yml', '自定义-07.yml', 'other.yml'])
    scope = {'os': SimpleNamespace(listdir=listdir), 'os_utils': SimpleNamespace(get_path_under_work_dir=lambda *args: 'unused')}
    exec(compile(ast.Module(body=[method], type_ignores=[]), relative, 'exec'), scope)
    allocator = scope[method.name]
    assert allocator() == '自定义-08'
    listdir.side_effect = PermissionError('locked config directory')
    with pytest.raises(PermissionError):
        allocator()
