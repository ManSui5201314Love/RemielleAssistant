"""调频物品的公开图片目录；不查询账号，不用名称推测图片。"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from one_dragon.utils import os_utils
from one_dragon.utils.log_utils import log
from zzz_od.miyoushe.record_models import official_image_url


def public_image_url(value: str) -> str:
    """官方图片及 Enka 音擎静态路径可用，其他来源拒绝进入下载队列。"""
    if not isinstance(value, str):
        return ''
    if official_image_url(value):
        return value
    return value if re.fullmatch(r'https://enka\.network/ui/zzz/Weapon_[A-Za-z0-9_]+\.png', value) else ''


@lru_cache(maxsize=1)
def weapon_images() -> dict[int, str]:
    """读取随程序分发的物品 ID 映射，目录损坏只影响可选图片。"""
    path = Path(os_utils.get_resource_path('assets', 'game_data', 'gacha_weapon_images.json'))
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        images = data['images']
        if not isinstance(images, dict) or len(images) > 1000:
            raise ValueError('images')
        result = {}
        for identity, relative in images.items():
            if (not isinstance(identity, str) or not identity.isascii() or not identity.isdecimal()
                    or not 0 < int(identity) < 10_000_000 or not isinstance(relative, str)):
                raise ValueError('identity')
            url = public_image_url(f'https://enka.network{relative}')
            if not url:
                raise ValueError('image path')
            result[int(identity)] = url
        return result
    except (OSError, ValueError, KeyError, TypeError):
        log.warning('音擎图片目录无法读取，未匹配的图片显示未知', exc_info=True)
        return {}
