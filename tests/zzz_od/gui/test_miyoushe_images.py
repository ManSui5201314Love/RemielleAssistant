"""图片解码边界、异步更新与账号切换的离线回归，不访问网络。"""
import os
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from zzz_od.gui.widgets.miyoushe_dashboard import illustrated_gacha
from zzz_od.gui.widgets.miyoushe_images import (
    MiyousheImages,
    MiyoushePicture,
    decode_image,
)


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_image_decoder_rejects_invalid_svg_and_unreasonable_dimensions(app):
    assert decode_image(b'not an image').isNull()
    assert decode_image(b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>').isNull()
    image = QImage(5000, 1, QImage.Format.Format_RGB32)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, 'PNG')
    assert decode_image(bytes(buffer.data())).isNull()
    buffer.close()
    image = QImage(10, 20, QImage.Format.Format_RGB32)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, 'PNG')
    assert not decode_image(bytes(buffer.data())).isNull()


def test_picture_switch_and_logout_ignore_a_late_previous_image(app, monkeypatch):
    loader = MiyousheImages()
    monkeypatch.setattr(loader, 'get', Mock(return_value=None))
    monkeypatch.setattr(MiyousheImages, 'shared', lambda: loader)
    widget = MiyoushePicture()
    first = 'https://act-webstatic.mihoyo.com/first.png'
    second = 'https://act-webstatic.mihoyo.com/second.png'
    image = QImage(30, 30, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.red)
    try:
        widget.set_source(first, '账号一')
        widget.set_source(second, '账号二')
        loader.ready.emit(first, image)
        assert widget.image.isNull()
        loader.ready.emit(second, image)
        assert not widget.image.isNull()
        widget.set_source('')
        loader.ready.emit(second, image)
        assert widget.image.isNull() and widget.text() == '图片未知'
    finally:
        widget.close()
        loader.deleteLater()


def test_gacha_links_images_by_item_id_and_keeps_unknown_images_unknown():
    icon = 'https://act-webstatic.mihoyo.com/agent.png'
    sections = {'agents': {'ok': True, 'data': [{'id': 1581, 'name': '蕾米埃尔', 'icon_url': icon}]},
        'gacha': {'ok': True, 'data': {'pools': {'pool': {'ok': True, 'data': {'records': [
            {'id': '2', 'name': '不同文本', 'item_id': 1581, 'item_type': '代理人', 'rarity': 'S', 'time': '2026-12-05'},
            {'id': '1', 'name': '蕾米埃尔', 'item_id': 9999, 'item_type': '代理人', 'rarity': 'S', 'time': '2026-12-04'},
        ]}}}}}}
    result = illustrated_gacha(sections, s_only=True)
    assert result[0]['icon_url'] == icon
    assert result[1]['icon_url'] == ''


def test_mixed_s_rank_results_include_weapons_and_use_typed_image_identity():
    agent_icon = 'https://act-webstatic.mihoyo.com/agent.png'
    sections = {'agents': {'ok': True, 'data': [
        {'id': 14158, 'name': '不同类型同 ID', 'icon_url': agent_icon}]},
        'gacha': {'ok': True, 'data': {'pools': {'mixed': {'ok': True, 'data': {'records': [
            {'id': '3', 'name': '代理人', 'item_id': 14158, 'item_type': 'ITEM_TYPE_AVATAR',
             'rarity': 'S', 'time': '2026-12-05T10:00:00'},
            {'id': '2', 'name': '音擎', 'item_id': 12001, 'item_type': 'ITEM_TYPE_WEAPON',
             'rarity': 'B', 'time': '2026-12-04T10:00:00'},
            {'id': '1', 'name': '空羽复归之诗', 'item_id': 14158, 'item_type': 'ITEM_TYPE_WEAPON',
             'rarity': 'S', 'time': '2026-12-03T10:00:00'},
        ]}}}}}}
    results = illustrated_gacha(sections, s_only=True)
    assert [row['item_type'] for row in results] == ['代理人', '音擎']
    assert results[0]['icon_url'] == agent_icon and results[0]['interval'] == 2
    assert results[1]['icon_url'] == 'https://enka.network/ui/zzz/Weapon_S_1581.png'
    assert 'interval' not in results[1]


def test_unknown_weapon_id_does_not_borrow_an_agent_image():
    sections = {'agents': {'ok': True, 'data': [{'id': 9999, 'icon_url': 'https://act-webstatic.mihoyo.com/agent.png'}]},
        'gacha': {'ok': True, 'data': {'pools': {'one': {'ok': True, 'data': {'records': [
            {'id': '1', 'name': '未收录音擎', 'item_id': 9999, 'item_type': '音擎',
             'rarity': 'S', 'time': '2026-12-05'},
        ]}}}}}}
    assert illustrated_gacha(sections)[0]['icon_url'] == ''


@pytest.mark.parametrize('url', [
    'https://enka.network.evil.invalid/ui/zzz/Weapon_S_1581.png',
    'https://enkaXnetwork/ui/zzz/Weapon_S_1581Xpng',
    'https://enka.network/ui/zzz/../private.png',
    'https://enka.network/ui/zzz/Weapon_S_1581.png?uid=private',
    'https://private@enka.network/ui/zzz/Weapon_S_1581.png',
    'http://enka.network/ui/zzz/Weapon_S_1581.png',
    'https://enka.network/ui/zzz/Avatar.png',
])
def test_weapon_image_allowlist_does_not_allow_other_hosts_or_account_queries(url):
    from zzz_od.miyoushe.item_images import public_image_url

    assert public_image_url(url) == ''


def test_weapon_catalog_is_optional_and_never_turns_a_bad_path_into_a_request(tmp_path, monkeypatch):
    from zzz_od.miyoushe.item_images import weapon_images

    path = tmp_path / 'catalog.json'
    monkeypatch.setattr('zzz_od.miyoushe.item_images.os_utils.get_resource_path', lambda *args: str(path))
    weapon_images.cache_clear()
    try:
        assert weapon_images() == {}
        weapon_images.cache_clear()
        path.write_text('{"images":{"14158":"/ui/zzz/Weapon_S_1581.png?uid=private"}}', encoding='utf-8')
        assert weapon_images() == {}
    finally:
        weapon_images.cache_clear()


def test_s_rank_intervals_only_use_consecutive_visible_records_of_the_same_pool():
    def record(identity, rarity):
        return {'id': str(identity), 'item_id': 1, 'name': '演示记录', 'rarity': rarity,
                'time': '2026-12-05T10:00:00+08:00'}

    sections = {'gacha': {'ok': True, 'data': {'pools': {
        'one': {'ok': True, 'data': {'complete': False, 'records': [
            record(8, 'B'), record(7, 'S'), record(6, 'A'), record(5, 'B'), record(4, 'S')]}},
        'two': {'ok': True, 'data': {'complete': True, 'records': [record(3, 'S'), record(2, 'B')]}},
    }}}}
    result = {row['id']: row for row in illustrated_gacha(sections, s_only=True)}
    assert result['7']['interval'] == 3
    assert result['7']['pool'] == 'one'
    assert 'interval' not in result['4']
    assert 'interval' not in result['3']
    assert all('pity' not in row for row in result.values())
