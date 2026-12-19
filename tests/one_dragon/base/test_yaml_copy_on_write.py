"""第一次修改默认配置只能写入用户副本。"""
import pytest

from one_dragon.base.config.yaml_config import YamlConfig


@pytest.mark.parametrize('method', ['save', 'save_diy', 'same'])
@pytest.mark.parametrize('bundled', [True, False])
def test_initial_save_switches_from_template_to_the_writable_copy(tmp_path, monkeypatch, method, bundled):
    root = tmp_path / 'user'
    root.mkdir()
    template = tmp_path / 'bundle.yml' if bundled else root / 'palette.sample.yml'
    template.write_bytes(b'color: pink\n')
    target = root / 'palette.yml'
    monkeypatch.setattr('one_dragon.utils.os_utils.get_path_under_work_dir', lambda *parts: str(root))
    monkeypatch.setattr('one_dragon.utils.os_utils.get_resource_path', lambda *parts, **kwargs: str(template))

    config = YamlConfig('palette', sample=not bundled)
    assert config.get('color') == 'pink' and not target.exists()
    if method == 'save_diy':
        config.save_diy('color: lilac\n')
    elif method == 'same':
        config.save()
    else:
        config.update('color', 'lilac')
    assert template.read_bytes() == b'color: pink\n'
    assert config.file_path == str(target)
    assert YamlConfig('palette').get('color') == ('pink' if method == 'same' else 'lilac')
    config.update('color', 'rose')
    assert template.read_bytes() == b'color: pink\n'
    assert YamlConfig('palette').get('color') == 'rose'
