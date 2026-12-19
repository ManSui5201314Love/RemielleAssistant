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
_SIMPLE_DAILY = re.compile(r'(?>请|你|给我|帮我|替我|麻烦|把|我|今天|今日|按老样子|照常|照旧|的|来|做|跑|处理|安排|一下|一遍|执行|清理|清|完成|下|个|一套|一轮|全部|所有)*'
                           r'日常(?:任务)?(?:吧|了|清了|做了|跑了|做完|清完|一遍|一下|弄好|就行|照旧|照常|照旧来|按老样子|[跑做清]一下)*')


def simple_daily(text: str) -> bool:
    """纯粹的日常请求不应因模型多填了任务而扩大范围。"""
    return len(text) <= 80 and bool(_SIMPLE_DAILY.fullmatch(re.sub(r'[\s，。！？!,.~～]', '', text).removeprefix('蕾米埃尔')))


# “咖啡先不喝”和“不喝咖啡”都算排除；后置否定不能越过下一个任务的名称。
_DECLINE_AFTER = re.compile(
    r'^\s*(?:今天|这次|也|就|先|都|暂时)*(?:不(?:要|用|做|跑|买|喝|刷|开|领|刮|碰)|别|跳过|取消|算了)'
    r'(?:再|做|跑|买|喝|刷|开|领|刮|碰|了|吧|啦|哦)*\s*(?=$|[，。！,;；、]|然后|再去)'
)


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
            # “咖啡先别喝，录像店照常”中的“别”只影响上一项。
            prefix = re.split(r'但|然后|[，。；,;]', prefix)[-1]
        if re.search(r'不(?:要|用|需|包括|含|做|跑|买|喝|刷|开|领|刮|点|去|碰|动)|别|排除|跳过|去掉|取消|除去', prefix):
            negative = True
        key = terms[match.group()]
        if negative or _DECLINE_AFTER.match(text[match.end():]):
            excluded.add(key)
        elif key not in selected:
            selected.append(key)
        last = match.end()
    return [key for key in selected if key not in excluded], excluded


def daily_scope(text: str, names: dict[str, str]) -> tuple[bool, set[str]]:
    """只说日常或只排除了几项时，仍以本人原来的顺序、副本和次数为准。"""
    selected, excluded = _mentioned(text, names)
    use_daily = simple_daily(text) or ('日常' in text and bool(excluded) and not selected)
    return use_daily, excluded


_DIGITS = '零一二三四五六七八九'
_REPETITIONS = re.compile(r'([+-]?[0-9一二两三四五六七八九十零〇百千万亿点.]+)\s*(?:次|把|轮)')


def _repeat_count(raw: str) -> int | None:
    """只接受完整的 1 到 99，不截取大数、小数或混写数字中的一部分。"""
    if re.fullmatch(r'[1-9][0-9]?', raw):
        return int(raw)
    raw = raw.replace('两', '二')
    if re.fullmatch(r'[一二三四五六七八九]', raw):
        return _DIGITS.index(raw)
    if re.fullmatch(r'[一二三四五六七八九]?十[一二三四五六七八九]?', raw):
        tens, ones = raw.split('十')
        return 10 * _DIGITS.index(tens or '一') + _DIGITS.index(ones or '零')
    return None


def remembered_mission(preference: str, missions: dict[str, str]) -> tuple[str, int]:
    """只使用明确唯一的副本和次数；有歧义时留给人确认，避免自动选错。"""
    hits = [key for key, label in missions.items() if label.split(' · ')[-1] in preference]
    if len(hits) != 1:
        return '', 1
    label = missions[hits[0]].split(' · ')[-1]
    clauses = [part for part in re.split(r'[，,。；;、]', preference) if label in part]
    if len(clauses) != 1:
        return '', 1
    if re.search(r'(?:[0-9一二两三四五六七八九十])\s*(?:到|至|或|~|～|、)', clauses[0]):
        return '', 1
    counts = _REPETITIONS.findall(clauses[0])
    if not counts:
        return hits[0], 1
    times = _repeat_count(counts[0]) if len(counts) == 1 else None
    return (hits[0], times) if times is not None else ('', 1)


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
