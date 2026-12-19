"""米游社战绩白名单；接口缺失或无效的数值不能伪装成零。"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

GACHA_POOLS: dict[str, str] = {
    'GACHA_TYPE_PERMANENT': '常驻频道',
    'GACHA_TYPE_CHARACTER_UP': '独家频道',
    'GACHA_TYPE_WEAPON_UP': '音擎频道',
    'GACHA_TYPE_BANGBOO': '邦布频道',
    'GACHA_TYPE_CHARACTER_RETURN': '代理人返场',
    'GACHA_TYPE_WEAPON_RETURN': '音擎返场',
}


def gacha_item_type(value: str) -> str:
    """把官方枚举和已有中文类型归一，不用频道替代物品的实际类型。"""
    return {'ITEM_TYPE_AVATAR': '代理人', 'ITEM_TYPE_WEAPON': '音擎',
            'ITEM_TYPE_BANGBOO': '邦布', 'ITEM_TYPE_BUDDY': '邦布',
            '代理人': '代理人', '音擎': '音擎', '邦布': '邦布'}.get(value, '未知')


def dashboard_for_model(result: dict[str, Any]) -> dict[str, Any]:
    """聊天只附带有限明细与真实计数；界面缓存仍保留完整的本轮记录。"""
    compact = deepcopy(result)
    sections = compact.get('sections', {})
    for name in ('agents', 'bangboos'):
        section = sections.get(name, {})
        if section.get('ok'):
            rows = section['data']
            section['synced_count'] = len(rows)
            section['records_truncated'] = len(rows) > 100
            section['data'] = rows[:100]
            for row in section['data']:
                row.pop('icon_url', None)
                row.pop('art_url', None)
    for pool in sections.get('gacha', {}).get('data', {}).get('pools', {}).values():
        if not pool.get('ok'):
            continue
        data = pool['data']
        records = data['records']
        data.update(synced_count=len(records), s_count=sum(item['rarity'] == 'S' for item in records),
                    recent_s_items=[item for item in records if item['rarity'] == 'S'][:5],
                    records_truncated=len(records) > 10, records=records[:10])
    return compact


def number(value: Any, maximum: int = 100_000_000) -> int:
    """允许接口的十进制数字字符串，排除布尔值和越界值。"""
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 10:
        value = int(value)
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError('number')
    return value


def text(value: Any, maximum: int = 100) -> str:
    """只传递有限的展示文本，不解析富文本或远端资源。"""
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise ValueError('text')
    return value


def official_image_url(value: Any) -> str:
    """图片只允许接口使用的公开官方 CDN，拒绝凭据、查询参数和重定向来源。"""
    if not isinstance(value, str) or len(value) > 2048 or any(ord(c) <= 32 for c in value):
        return ''
    try:
        parsed = urlsplit(value)
    except ValueError:
        return ''
    if (parsed.scheme != 'https' or parsed.netloc != 'act-webstatic.mihoyo.com'
            or parsed.query or parsed.fragment or '\\' in parsed.path
            or '..' in parsed.path.split('/')
            or not parsed.path.lower().endswith(('.png', '.webp', '.jpg', '.jpeg'))):
        return ''
    return value


def profile_data(data: dict[str, Any]) -> dict[str, Any]:
    stats = data['stats']
    result = {key: number(stats[source]) for key, source in (
        ('active_days', 'active_days'), ('agent_count', 'avatar_num'),
        ('bangboo_count', 'buddy_num'), ('achievements', 'achievement_count'))}
    if stats.get('world_level_name'):
        result['reputation'] = text(stats['world_level_name'])
    if 'cur_period_zone_layer_count' in stats:
        result['shiyu_frontiers'] = number(stats['cur_period_zone_layer_count'])
    return result


def roster_data(data: dict[str, Any], *, bangboo: bool = False) -> list[dict[str, Any]]:
    items = data['list' if bangboo else 'avatar_list']
    if not isinstance(items, list) or len(items) > 500:
        raise ValueError('roster')
    result = []
    seen = set()
    for item in items:
        identity = number(item['id'], 10_000_000)
        if identity in seen or identity == 0 or item['rarity'] not in {'S', 'A'}:
            raise ValueError('identity')
        seen.add(identity)
        row = {'id': identity, 'name': text(item['name' if bangboo else 'name_mi18n']),
               'level': number(item['level'], 1000), 'rarity': item['rarity'],
               'rank': number(item['star' if bangboo else 'rank'], 10)}
        if type(item.get('is_chosen')) is bool:
            row['chosen'] = item['is_chosen']
        for key, source in (() if bangboo else (('element', 'element_type'), ('specialty', 'avatar_profession'))):
            if source in item:
                row[key] = number(item[source], 1000)
        for key, source in (('icon_url', 'bangboo_square_url' if bangboo else 'role_square_url'),
                            ('art_url', 'hollow_icon_path')):
            url = official_image_url(item.get(source))
            if url:
                row[key] = url
        result.append(row)
    return sorted(result, key=lambda item: (-item['level'], item['rarity'] != 'S', item['id']))


def gacha_records(data: dict[str, Any]) -> list[dict[str, Any]]:
    items = data['gacha_item_list']
    if not isinstance(items, list) or len(items) > 100:
        raise ValueError('gacha')
    result = []
    for item in items:
        identity = str(item['id'])
        if not identity.isascii() or not identity.isdecimal() or not 1 <= len(identity) <= 40:
            raise ValueError('identity')
        if item['rarity'] not in {'S', 'A', 'B'}:
            raise ValueError('rarity')
        moment = item['date']
        timestamp = datetime(**{key: number(moment[key], 9999) for key in
                               ('year', 'month', 'day', 'hour', 'minute', 'second')},
                             tzinfo=timezone(timedelta(hours=8)))
        result.append({'id': identity, 'name': text(item['item_name']), 'rarity': item['rarity'],
                       'item_type': gacha_item_type(text(item['item_type'])),
                       'item_id': number(item['item_id'], 10_000_000),
                       'time': timestamp.isoformat()})
    return result
