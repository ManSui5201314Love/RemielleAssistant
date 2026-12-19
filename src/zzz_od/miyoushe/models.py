"""米游社的有限数据结构，凭据不参与对象展示。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

COOKIE_NAMES: frozenset[str] = frozenset({
    'ltoken', 'ltoken_v2', 'ltuid', 'ltuid_v2', 'ltmid_v2',
    'cookie_token', 'cookie_token_v2', 'account_id', 'account_id_v2', 'account_mid_v2',
})


@dataclass(frozen=True, slots=True)
class Role:
    """用户明确选定的国服绝区零角色。"""

    uid: str
    region: str
    nickname: str
    region_name: str
    level: int

    def __post_init__(self) -> None:
        if (not isinstance(self.uid, str) or not self.uid.isascii() or not self.uid.isdigit()
                or not 6 <= len(self.uid) <= 20 or self.region not in {'prod_gf_cn', 'prod_qd_cn'}
                or not isinstance(self.nickname, str) or len(self.nickname) > 100
                or not isinstance(self.region_name, str) or len(self.region_name) > 100
                or type(self.level) is not int or not 0 <= self.level <= 1000):
            raise ValueError('米游社角色数据格式无效')


@dataclass(frozen=True, slots=True, repr=False)
class Credentials:
    """仅供传输与加密保存，不得作为模型输入。"""

    uid: str
    device_id: str
    cookies: dict[str, str] = field(repr=False)
    device_fp: str = ''
    device_fp_time: int = 0

    def __post_init__(self) -> None:
        if (not isinstance(self.uid, str) or not self.uid.isascii() or not self.uid.isdigit()
                or not 1 <= len(self.uid) <= 20 or not isinstance(self.device_id, str)
                or not 16 <= len(self.device_id) <= 64 or not self.device_id.isascii() or not self.device_id.isalnum()
                or not isinstance(self.device_fp, str)
                or (self.device_fp and (len(self.device_fp) != 13 or any(c not in '0123456789abcdefABCDEF' for c in self.device_fp)))
                or type(self.device_fp_time) is not int or self.device_fp_time < 0
                or not isinstance(self.cookies, dict) or not set(self.cookies) <= COOKIE_NAMES
                or not any(self.cookies.get(k) for k in ('ltoken', 'ltoken_v2', 'cookie_token', 'cookie_token_v2'))
                or any(not isinstance(v, str) or not v or len(v) > 4096
                       or any(ord(c) < 33 or ord(c) > 126 or c in ';,' for c in v)
                       for v in self.cookies.values())):
            raise ValueError('米游社登录凭据格式无效，请重新扫码')


@dataclass(frozen=True, slots=True, repr=False)
class QRLogin:
    """二维码票据仅在当前登录过程中存活。"""

    url: str
    ticket: str
    device_id: str

    def __post_init__(self) -> None:
        parsed = urlsplit(self.url)
        host = parsed.hostname or ''
        if (parsed.scheme != 'https' or parsed.username or parsed.password
                or parsed.port not in {None, 443} or len(self.url) > 2048
                or not any(host == root or host.endswith('.' + root) for root in ('miyoushe.com', 'mihoyo.com'))
                or not isinstance(self.ticket, str) or not 1 <= len(self.ticket) <= 512):
            raise ValueError('米游社二维码格式无效')


def notes_data(data: dict[str, Any]) -> dict[str, Any]:
    """只返回已定义的便笺字段；未知字段不会整体透传。"""
    def number(value: Any, minimum: int = 0, maximum: int = 100_000_000) -> int:
        if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 9:
            value = int(value)
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError('米游社便笺数字格式无效')
        return value

    def progress(value: Any, current: str = 'current', maximum: str = 'max') -> dict[str, int]:
        if not isinstance(value, dict):
            raise ValueError('米游社便笺进度格式无效')
        return {'current': number(value.get(current)), 'maximum': number(value.get(maximum), 1)}

    energy = data.get('energy')
    if not isinstance(energy, dict):
        raise ValueError('米游社便笺电量格式无效')
    result: dict[str, Any] = {'energy': progress(energy.get('progress'))}
    if 'restore' in energy:
        result['energy']['restore_seconds'] = number(energy['restore'])
    if 'vitality' in data:
        result['engagement'] = progress(data['vitality'])
    if data.get('card_sign') in {'CardSignDone', 'CardSignNo', 'CardSignNotDone'}:
        result['scratch_card'] = 'done' if data['card_sign'] == 'CardSignDone' else 'pending'
    sale = data.get('vhs_sale')
    if isinstance(sale, dict):
        states = {'SaleStateDone': 'revenue_available', 'SaleStateNo': 'closed', 'SaleStateDoing': 'open'}
        result['video_store'] = states.get(sale.get('sale_state'), 'unknown')
    for key, current, maximum in (('bounty_commission', 'num', 'total'), ('survey_points', 'num', 'total'),
                                   ('weekly_task', 'cur_point', 'max_point')):
        if isinstance(data.get(key), dict) and data[key].get(maximum):
            result[key] = progress(data[key], current, maximum)
    return result
