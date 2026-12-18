"""用户口中的日常来自当前账号有效偏好，临时要求不改动长期约定。"""
from __future__ import annotations

import re
from typing import Any

from zzz_od.ai.memory_tools import MemoryTools

MINIMAL_DAILY = ('daily_signin', 'coffee', 'random_play', 'engagement_reward')
SIGN_IN = {'scratch_card': '刮刮卡', 'hou_hou_bakery': '吼吼饼铺', 'trigrams_collection': '卦象集录'}
DAILY_TOPIC = '日常安排'
_ALIASES = {
    'scratch_card': ('刮刮卡', '刮卡', '刮奖', '刮彩票'),
    'coffee': ('咖啡',),
    'random_play': ('录像店', '录影店', '开店'),
    'engagement_reward': ('活跃度', '活跃奖励', '领活跃'),
    'charge_plan': ('体力', '电量', '刷本', '刷材料', '丁尼', '代理人经验', '音擎经验', '驱动盘经验'),
    'email': ('邮件', '邮箱'),
    'city_fund': ('丽都城募', '城募'),
    'daily_signin': ('每日签到', '签到', *SIGN_IN.values(), '刮卡', '刮奖', '刮彩票'),
    'notorious_hunt': ('恶名狩猎',),
    'lost_void': ('迷失之地', '零号空洞'),
    'shiyu_defense': ('式舆防卫战', '式舆'),
}
_DEFINITION = re.compile(r'(?:我的日常|我认为的日常|我说的日常|日常任务|每天的日常|日常安排|以后.{0,6}日常|平时.{0,5}日常)'
                         r'(?:任务)?(?:就|都|只|通常|一般|固定|默认|每天|是|指|包括|算|按|为|要|[：:])+')
_TEMPORARY = re.compile(r'今天|这次|这回|本次|临时|明天|今晚|这周|本周|如果|假设|比如|例如|不要记|不用记|别记|怎么|为什么|能不能|要不要|是否|什么|[?？]')
_SIMPLE_DAILY = re.compile(r'(?>请|你|给我|帮我|替我|麻烦|把|我|今天|的|来|做|跑|处理|安排|一下|一遍|执行|清理|清|完成|下|个|一套|一轮|全部|所有)*'
                           r'日常(?:任务)?(?:吧|了|清了|做了|跑了|做完|清完|一遍|一下|弄好|就行)*')


def simple_daily(text: str) -> bool:
    """纯粹的日常请求不应因模型多填了任务而扩大范围。"""
    return len(text) <= 80 and bool(_SIMPLE_DAILY.fullmatch(re.sub(r'[\s，。！？!,.~～]', '', text).removeprefix('蕾米埃尔')))


def _mentioned(text: str, names: dict[str, str]) -> tuple[list[str], set[str]]:
    terms = {alias: key for key in names for alias in (*_ALIASES.get(key, ()), names[key]) if alias and alias != '未知任务'}
    if not terms:
        return [], set()
    matches = re.finditer('|'.join(map(re.escape, sorted(terms, key=len, reverse=True))), text)
    selected: list[str] = []
    excluded: set[str] = set()
    last = 0
    negative = False
    for match in matches:
        prefix = text[last:match.start()]
        if re.search(r'但|然后|再|只要|照常|[，。；,;]', prefix):
            negative = False
        if re.search(r'不(?:要|用|需|包括|含|做|跑|买|喝|刷|开|领|刮|点|去|碰)|别|排除|跳过|去掉|取消|除去', prefix):
            negative = True
        key = terms[match.group()]
        if negative:
            excluded.add(key)
        elif key not in selected:
            selected.append(key)
        last = match.end()
    return [key for key in selected if key not in excluded], excluded


def exclude_declined(keys: list[str], text: str, names: dict[str, str]) -> list[str]:
    """保留用户本轮明确排除的约束，即使模型仍提议了该任务。"""
    _, excluded = _mentioned(text, names)
    return [key for key in keys if key not in excluded]


def remembered_mission(preference: str, missions: dict[str, str]) -> tuple[str, int]:
    """只使用清楚、唯一的副本名称，含糊的材料仍留给人选择。"""
    hits = [key for key, label in missions.items() if label.split(' · ')[-1] in preference]
    if len(hits) != 1:
        return '', 1
    label = missions[hits[0]].split(' · ')[-1]
    clause = next(part for part in re.split(r'[，,。；;、]', preference) if label in part)
    counts = re.findall(r'(?<![0-9])([1-9][0-9]?|[一二两三四五六七八九十])\s*(?:次|把|轮)', clause)
    if len(counts) != 1:
        return hits[0], 1
    raw = counts[0].replace('两', '二')
    return hits[0], int(raw) if raw.isdigit() else '零一二三四五六七八九十'.index(raw)


def sign_in_choice(text: str) -> str:
    """每日签到的三个互斥商店只允许一次点名其中一个。"""
    selected, _ = _mentioned(text, SIGN_IN)
    if len(selected) > 1:
        raise ValueError('刮刮卡、吼吼饼铺和卦象集录共用每日奖励，请只选一个')
    return selected[0] if selected else ''


def remember_daily(tools: MemoryTools, text: str) -> bool:
    """只自动收录明确的一句日常定义。其余表达交给原有记忆工具核对原话。"""
    if not _DEFINITION.search(text) or len(text) > 400 or _TEMPORARY.search(text):
        return False
    if not any(word in text for aliases in _ALIASES.values() for word in aliases):
        return False
    result = tools.execute('remember_memory', {
        'kind': 'preference', 'topic': DAILY_TOPIC, 'text': text, 'evidence': text,
    })
    return result.get('ok') is True


def daily_choice(names: dict[str, str], entries: list[dict[str, Any]]) -> tuple[list[str], str, str]:
    """取最近一条可解释的本人日常偏好，保留提及顺序，排除明确不要的项目。"""
    minimal = [key for key in MINIMAL_DAILY if key in names]
    if 'daily_signin' not in names and 'scratch_card' in names:
        minimal.insert(0, 'scratch_card')
    for entry in sorted(entries, key=lambda row: row['updated_at'], reverse=True):
        text = entry['text']
        if (entry['kind'] == 'address' or _TEMPORARY.search(text)
                or not ('日常' in entry['topic'] or _DEFINITION.search(text))):
            continue
        selected, excluded = _mentioned(text, names)
        if selected or excluded:
            keys = selected or [key for key in minimal if key not in excluded]
            return keys, '按你的日常记忆', text
    return minimal, '精简日常', ''
