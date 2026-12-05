"""固定接口的米游社扫码和只读查询，不记录原始响应及凭据。"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import replace
from threading import Event
from typing import Any
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, uuid4, uuid5

import requests

from zzz_od.miyoushe.models import COOKIE_NAMES, Credentials, QRLogin, Role, notes_data
from zzz_od.miyoushe.record_models import (
    GACHA_POOLS,
    gacha_records,
    profile_data,
    roster_data,
)

PASSPORT: str = 'https://passport-api.miyoushe.com/account/ma-cn-passport/web/'
ROLES: str = 'https://api-takumi.mihoyo.com/binding/api/getUserGameRolesByCookie'
NOTES: str = 'https://api-takumi-record.mihoyo.com/event/game_record_zzz/api/zzz/note'
DEVICE_FP: str = 'https://public-data-api.mihoyo.com/device-fp/api/getFp'
APP_VERSION: str = '2.109.0'


class MiyousheError(RuntimeError):
    """可直接展示的错误；外部 message 不进入错误文本。"""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind: str = kind


class MiyousheClient:
    """每个请求显式传递取消标记，不保留共享 CookieJar。"""

    def __init__(self, request: Callable[..., Any] | None = None) -> None:
        self._request: Callable[..., Any] = request or requests.request

    @staticmethod
    def _headers(device: str) -> dict[str, str]:
        return {'Accept': 'application/json', 'Content-Type': 'application/json',
                'User-Agent': 'Mozilla/5.0 (Linux; Android 12) miHoYoBBS/2.109.0',
                'x-rpc-app_id': 'bll8iq97cem8', 'x-rpc-client_type': '4',
                'x-rpc-device_id': device, 'x-rpc-app_version': '2.109.0',
                'x-rpc-channel': 'miyousheluodi', 'x-rpc-sys_version': '12',
                'Referer': 'https://act.mihoyo.com/'}

    def _call(self, method: str, url: str, headers: dict[str, str], cancel: Event,
              body: dict[str, Any] | None = None, query: dict[str, str] | None = None,
              qr: bool = False) -> tuple[dict[str, Any], dict[str, str]]:
        if cancel.is_set():
            raise MiyousheError('cancelled', '米游社请求已取消')
        response = None
        deadline = time.monotonic() + 25
        try:
            response = self._request(method, url, headers=headers, json=body, params=query,
                                     timeout=(5, 10), stream=True, allow_redirects=False)
            if response.status_code == 429:
                raise MiyousheError('rate_limited', '米游社请求过于频繁，请稍后再试')
            if response.status_code != 200:
                raise MiyousheError('network', f'米游社服务暂不可用（HTTP {response.status_code}），请稍后重试')
            buffer = bytearray()
            for chunk in response.iter_content(chunk_size=4096):
                if cancel.is_set():
                    raise MiyousheError('cancelled', '米游社请求已取消')
                buffer.extend(chunk)
                if len(buffer) > 1_000_000 or time.monotonic() > deadline:
                    raise MiyousheError('protocol', '米游社响应过大或超过时限，请稍后重试')
            if cancel.is_set():
                raise MiyousheError('cancelled', '米游社请求已取消')
            result = json.loads(buffer)
            if not isinstance(result, dict) or type(result.get('retcode')) is not int:
                raise ValueError('retcode')
            code = result['retcode']
            if code != 0 and not (qr and code in {-3501, -3505}):
                if code in {-100, -111, 10001, 10010}:
                    raise MiyousheError('expired', '米游社登录已失效，请重新扫码')
                if code in {10035, 10041, 5003, 10053}:
                    raise MiyousheError('device_auth', '米游社设备认证未通过，请稍后刷新便笺；仍失败时可重新扫码')
                if code in {1034, -999, -3101, -3102}:
                    raise MiyousheError('verification', '米游社要求安全验证，请先在米游社 App 完成验证后重试')
                if code in {10102, 10104}:
                    raise MiyousheError('not_public', '请在米游社 App 的绝区零游戏便笺中开启数据展示后重试')
                raise MiyousheError('api', f'米游社接口返回错误（{code}），请稍后重试')
            if code == 0 and not isinstance(result.get('data'), dict):
                raise ValueError('data')
            cookies = {key: value for key, value in response.cookies.get_dict().items() if key in COOKIE_NAMES}
            return result, cookies
        except requests.RequestException:
            if cancel.is_set():
                raise MiyousheError('cancelled', '米游社请求已取消') from None
            raise MiyousheError('network', '连接米游社超时或中断，请检查网络后重试') from None
        except (ValueError, TypeError, RecursionError):
            raise MiyousheError('protocol', '米游社返回的数据格式已变化，未使用该结果') from None
        finally:
            if response is not None:
                response.close()

    def create_qr(self, cancel: Event) -> QRLogin:
        """只向米游社请求二维码，不尝试其他登录方式。"""
        device = uuid4().hex
        result, _ = self._call('POST', PASSPORT + 'createQRLogin', self._headers(device), cancel, body={})
        try:
            data = result['data']
            return QRLogin(data['url'], data['ticket'], device)
        except (ValueError, KeyError, TypeError):
            raise MiyousheError('protocol', '米游社二维码数据格式无效，请重新获取') from None

    def poll_qr(self, qr: QRLogin, cancel: Event) -> tuple[str, Credentials | None]:
        """一次轮询；等待间隔、总时限及身份由控制器管理。"""
        result, cookies = self._call('POST', PASSPORT + 'queryQRLoginStatus', self._headers(qr.device_id), cancel,
                                      body={'ticket': qr.ticket}, query={'ticket': qr.ticket}, qr=True)
        if result['retcode'] in {-3501, -3505}:
            return 'expired', None
        data = result['data']
        state = str(data.get('status', '')).lower()
        if state in {'init', 'created', 'pending'}:
            return 'pending', None
        if state in {'scanned', 'scannedwaitingconfirmation'}:
            return 'scanned', None
        if state == 'expired':
            return 'expired', None
        if state != 'confirmed':
            raise MiyousheError('protocol', '米游社返回了未知扫码状态，请重新获取二维码')
        # 网页通道主要通过 Set-Cookie 下发，兼容已公开的内嵌 token/cookie 结构。
        for token in data.get('tokens', []) if isinstance(data.get('tokens'), list) else []:
            if (isinstance(token, dict) and type(token.get('token_type')) is int
                    and token['token_type'] in {2, 4} and isinstance(token.get('token'), str)):
                name = 'ltoken' if token['token_type'] == 2 else 'cookie_token'
                cookies[name + ('_v2' if token['token'].startswith('v2_') else '')] = token['token']
        inline = data.get('cookies', data.get('cookie', ''))
        lines = inline if isinstance(inline, list) else str(inline).split(';')
        for line in lines:
            if isinstance(line, str) and '=' in line:
                name, value = line.split(';', 1)[0].strip().split('=', 1)
                if name in COOKIE_NAMES:
                    cookies[name] = value
        user = data.get('user_info') or {}
        if not isinstance(user, dict):
            raise MiyousheError('protocol', '扫码已确认，但账号数据格式无效，请重新扫码')
        uid = str(user.get('aid') or cookies.get('ltuid_v2') or cookies.get('ltuid') or cookies.get('account_id_v2') or cookies.get('account_id') or '')
        if uid:
            for name in ('ltuid', 'ltuid_v2', 'account_id', 'account_id_v2'):
                cookies.setdefault(name, uid)
        if user.get('mid'):
            cookies.setdefault('ltmid_v2', user['mid'])
            cookies.setdefault('account_mid_v2', user['mid'])
        try:
            return 'confirmed', Credentials(uid, qr.device_id, cookies)
        except (ValueError, TypeError):
            raise MiyousheError('protocol', '扫码已确认，但未收到可用登录凭据，请重新扫码') from None

    def roles(self, auth: Credentials, cancel: Event) -> list[Role]:
        """仅查询当前登录账号绑定的绝区零角色。"""
        headers = self._headers(auth.device_id)
        headers['Cookie'] = self._cookie(auth)
        result, _ = self._call('GET', ROLES, headers, cancel, query={'game_biz': 'nap_cn'})
        try:
            items = result['data']['list']
            if not isinstance(items, list) or len(items) > 30 or any(not isinstance(item, dict) for item in items):
                raise ValueError('roles')
            roles = [Role(str(item['game_uid']), item['region'], item['nickname'], item.get('region_name', ''), item['level'])
                     for item in items if item.get('game_biz', 'nap_cn') == 'nap_cn']
            if len({role.uid for role in roles}) != len(roles):
                raise ValueError('duplicate')
            return roles
        except (ValueError, KeyError, TypeError):
            raise MiyousheError('protocol', '米游社角色列表格式无效，未更新绑定') from None

    @staticmethod
    def _cookie(auth: Credentials) -> str:
        return '; '.join(f'{name}={value}' for name, value in auth.cookies.items())

    def prepare_notes_credentials(self, auth: Credentials, cancel: Event, *, force: bool = False) -> Credentials:
        """申请官方设备认证，只发送固定兼容档案和本地随机标识，不采集硬件或传感器数据。"""
        now = int(time.time())
        if not force and auth.device_fp and 0 <= now - auth.device_fp_time < 3 * 24 * 3600:
            return auth
        fields = {'oaid': str(uuid5(NAMESPACE_URL, f'oaid:{auth.device_id}')),
                  'board': 'kalama', 'brand': 'Xiaomi', 'manufacturer': 'Xiaomi',
                  'model': '2211133C', 'osVersion': '13', 'sdkVersion': '33',
                  'packageName': 'com.mihoyo.hyperion', 'packageVersion': APP_VERSION}
        result, _ = self._call('POST', DEVICE_FP, {'Accept': 'application/json', 'Content-Type': 'application/json'},
                              cancel, body={
                                  'device_id': uuid5(NAMESPACE_URL, f'android_id:{auth.device_id}').hex[:16],
                                  'bbs_device_id': auth.device_id, 'seed_id': str(uuid4()),
                                  'seed_time': str(int(time.time() * 1000)), 'platform': '2',
                                  'device_fp': secrets.token_hex(7)[:13], 'app_name': 'bbs_cn',
                                  'ext_fields': json.dumps(fields, separators=(',', ':')),
                              })
        data = result['data']
        fp = data.get('device_fp')
        if (str(data.get('code')) != '200' or not isinstance(fp, str) or len(fp) != 13
                or any(c not in '0123456789abcdefABCDEF' for c in fp)):
            raise MiyousheError('device_auth', '米游社未签发有效设备认证，请稍后刷新便笺')
        return replace(auth, device_fp=fp, device_fp_time=now)

    def notes(self, auth: Credentials, role: Role, cancel: Event) -> dict[str, Any]:
        """便笺为米游社查询时的快照，不证明自动化任务已经完成。"""
        query = {'role_id': role.uid, 'server': role.region}
        result = self._record_request(auth, cancel, 'note', query)
        try:
            return notes_data(result)
        except (ValueError, TypeError):
            raise MiyousheError('protocol', '米游社便笺格式已变化，未使用该结果') from None

    def _record_request(self, auth: Credentials, cancel: Event, endpoint: str,
                        query: dict[str, str]) -> dict[str, Any]:
        """战绩查询复用便笺的签名与认证，不接受外部网络地址。"""
        headers = self._headers(auth.device_id)
        moment, nonce = int(time.time()), secrets.randbelow(100000) + 100001
        signature = f'salt=xV8v4Qu54lUKrEYFZkJhB8cuOh9Asafs&t={moment}&r={nonce}&b=&q={urlencode(sorted(query.items()))}'
        headers.update({'Cookie': self._cookie(auth), 'x-rpc-client_type': '5',
                        'x-rpc-app_version': APP_VERSION, 'x-rpc-sys_version': '13',
                        'x-rpc-device_name': 'Xiaomi 2211133C', 'x-rpc-device_model': '2211133C',
                        'Referer': 'https://webstatic.mihoyo.com/', 'X-Requested-With': 'com.mihoyo.hyperion',
                        'User-Agent': 'Mozilla/5.0 (Linux; Android 13; 2211133C) AppleWebKit/537.36 '
                                      '(KHTML, like Gecko) Version/4.0 Chrome/108.0.5359.128 '
                                      f'Mobile Safari/537.36 miHoYoBBS/{APP_VERSION}',
                        'DS': f'{moment},{nonce},{hashlib.md5(signature.encode()).hexdigest()}'})
        if auth.device_fp:
            headers['x-rpc-device_fp'] = auth.device_fp
        result, _ = self._call('GET', NOTES.removesuffix('note') + endpoint, headers, cancel, query=query)
        return result['data']

    def record(self, auth: Credentials, role: Role, cancel: Event, section: str) -> Any:
        """只读取白名单中的账号概况、代理人和邦布。"""
        endpoints = {'profile': 'index', 'agents': 'avatar/basic', 'bangboos': 'buddy/info'}
        if section not in endpoints:
            raise MiyousheError('invalid_arguments', '不支持的米游社战绩查询')
        data = self._record_request(auth, cancel, endpoints[section], {'role_id': role.uid, 'server': role.region})
        try:
            return profile_data(data) if section == 'profile' else roster_data(data, bangboo=section == 'bangboos')
        except (ValueError, TypeError, KeyError, OverflowError):
            raise MiyousheError('protocol', '米游社战绩数据格式已变化，未使用该结果') from None

    def gacha(self, auth: Credentials, role: Role, cancel: Event, pool: str,
              *, deadline: float | None = None) -> dict[str, Any]:
        """每个频道最多五页；重复游标、取消和总时限都能终止分页。"""
        if pool not in GACHA_POOLS:
            raise MiyousheError('invalid_arguments', '不支持的调频频道')
        records: dict[str, dict[str, Any]] = {}
        cursor = '0'
        complete = False
        for _ in range(5):
            if cancel.is_set():
                raise MiyousheError('cancelled', '米游社请求已取消')
            if deadline is not None and time.monotonic() >= deadline:
                break
            data = self._record_request(auth, cancel, 'gacha_record', {'uid': role.uid, 'region': role.region,
                                        'gacha_type': pool, 'end_id': cursor})
            try:
                page = gacha_records(data)
            except (ValueError, TypeError, KeyError, OverflowError):
                raise MiyousheError('protocol', '米游社调频记录格式已变化，未使用该结果') from None
            if not page:
                complete = True
                break
            unseen = [item for item in page if item['id'] not in records]
            records.update((item['id'], item) for item in page)
            next_cursor = page[-1]['id']
            if not unseen or next_cursor == cursor:
                break
            cursor = next_cursor
        return {'records': sorted(records.values(), key=lambda item: int(item['id']), reverse=True),
                'complete': complete, 'scope': '米游社接口当前可见记录；不代表账号全部历史'}

    def dashboard(self, auth: Credentials, role: Role, cancel: Event) -> dict[str, Any]:
        """单项查询失败不吞掉其他战绩；身份失效和取消立即向上传递。"""
        sections: dict[str, Any] = {}
        deadline = time.monotonic() + 90
        for section in ('notes', 'profile', 'agents', 'bangboos', *GACHA_POOLS):
            try:
                if cancel.is_set():
                    raise MiyousheError('cancelled', '米游社请求已取消')
                if time.monotonic() >= deadline:
                    raise MiyousheError('timeout', '本轮同步达到时限，请稍后刷新')
                data = (self.notes(auth, role, cancel) if section == 'notes' else
                        self.gacha(auth, role, cancel, section, deadline=deadline) if section in GACHA_POOLS else
                        self.record(auth, role, cancel, section))
                outcome = {'ok': True, 'data': data}
            except MiyousheError as error:
                if error.kind in {'cancelled', 'expired', 'device_auth'}:
                    raise
                outcome = {'ok': False, 'state': error.kind, 'error': str(error)}
            if section in GACHA_POOLS:
                sections.setdefault('gacha', {'ok': True, 'data': {'pools': {}}})['data']['pools'][section] = outcome
            else:
                sections[section] = outcome
        gacha = sections['gacha']
        pools = gacha['data']['pools']
        gacha['ok'] = any(pool['ok'] for pool in pools.values())
        if not gacha['ok']:
            gacha['error'] = '各调频频道均未能同步，请在详情中查看原因'
        if not any(section['ok'] for section in sections.values()):
            failure = sections['notes']
            raise MiyousheError(failure['state'], failure['error'])
        return {'sections': sections, 'partial': (any(not item['ok'] for item in sections.values())
                                                  or any(not item['ok'] for item in pools.values()))}
