"""米游社协议、字段边界与账号隔离，不使用真实凭据。"""
import json
import time
from dataclasses import replace
from threading import Event, Thread
from unittest.mock import Mock

import pytest
import requests

from zzz_od.miyoushe.client import MiyousheClient, MiyousheError
from zzz_od.miyoushe.models import Credentials, Role
from zzz_od.miyoushe.service import MiyousheService
from zzz_od.miyoushe.store import MiyousheStore


def response(data, cookies=None, status=200):
    value = Mock(status_code=status)
    value.cookies = requests.cookies.cookiejar_from_dict(cookies or {})
    value.iter_content.return_value = [json.dumps(data).encode()]
    return value


def client(*replies):
    transport = Mock(side_effect=replies)
    return MiyousheClient(request=transport), transport


def credentials():
    return Credentials('123456', 'a' * 32, {'ltuid_v2': '123456', 'ltoken_v2': 'v2_test-private'})


def test_qr_create_poll_confirm_whitelist_and_no_secret_repr():
    api, transport = client(response({'retcode': 0, 'data': {
        'url': 'https://user.miyoushe.com/qr?ticket=test', 'ticket': 'test'}}),
        response({'retcode': 0, 'data': {'status': 'Scanned'}}),
        response({'retcode': 0, 'data': {'status': 'Confirmed', 'user_info': {'aid': '123456', 'mid': 'abc'}}},
                 {'ltoken_v2': 'v2_test-private', 'tracking': 'never-store'}))
    qr = api.create_qr(Event())
    assert api.poll_qr(qr, Event())[0] == 'scanned'
    state, auth = api.poll_qr(qr, Event())
    assert state == 'confirmed' and auth.uid == '123456'
    assert auth.cookies['ltuid_v2'] == '123456'
    assert 'tracking' not in auth.cookies
    assert 'v2_test-private' not in repr(auth)
    assert 'test' not in repr(qr)
    for call in transport.call_args_list:
        assert call.kwargs['allow_redirects'] is False
        assert call.kwargs['timeout'] == (5, 10)


@pytest.mark.parametrize(('retcode', 'state'), [(-3501, 'expired'), (-3505, 'expired')])
def test_qr_expiration(retcode, state):
    api, _ = client(response({'retcode': 0, 'data': {'url': 'https://user.miyoushe.com/qr', 'ticket': 'x'}}),
                    response({'retcode': retcode, 'data': {}}))
    assert api.poll_qr(api.create_qr(Event()), Event())[0] == state


@pytest.mark.parametrize('url', ['http://user.miyoushe.com/qr', 'https://evil.test/qr', 'https://user.miyoushe.com@evil.test/qr'])
def test_untrusted_qr_url_rejected(url):
    api, _ = client(response({'retcode': 0, 'data': {'url': url, 'ticket': 'x'}}))
    with pytest.raises(MiyousheError):
        api.create_qr(Event())


@pytest.mark.parametrize(('code', 'kind'), [(-100, 'expired'), (10001, 'expired'), (1034, 'verification'),
                                          (10035, 'device_auth'), (-3102, 'verification'), (10102, 'not_public')])
def test_business_errors_are_typed_and_never_echo_raw_message(code, kind):
    api, _ = client(response({'retcode': code, 'message': 'private-cookie-and-ticket', 'data': {}}))
    with pytest.raises(MiyousheError) as result:
        api.roles(credentials(), Event())
    assert result.value.kind == kind
    assert 'private-cookie' not in str(result.value)


def test_roles_and_notes_only_export_allowed_validated_fields():
    api, _ = client(response({'retcode': 0, 'data': {'list': [
        {'game_biz': 'nap_cn', 'game_uid': '100000001', 'nickname': '共犯', 'region': 'prod_gf_cn',
         'region_name': '天空岛', 'level': 60, 'cookie': 'private'}]}}),
        response({'retcode': 0, 'data': {'energy': {'progress': {'current': 120, 'max': 240}, 'restore': 36000},
                                       'vitality': {'current': 300, 'max': 400}, 'card_sign': 'CardSignDone',
                                       'vhs_sale': {'sale_state': 'SaleStateDoing'}, 'cookie': 'private'}}))
    role = api.roles(credentials(), Event())[0]
    note = api.notes(credentials(), role, Event())
    assert role.uid == '100000001'
    assert note['energy'] == {'current': 120, 'maximum': 240, 'restore_seconds': 36000}
    assert note['engagement'] == {'current': 300, 'maximum': 400}
    assert note['scratch_card'] == 'done'
    assert note['video_store'] == 'open'
    assert 'private' not in json.dumps(note) + repr(role)


@pytest.mark.parametrize('energy', [None, {}, {'progress': {'current': True, 'max': 240}},
                                   {'progress': {'current': -1, 'max': 240}}, {'progress': {'current': 1, 'max': 0}}])
def test_malformed_notes_fail_instead_of_inventing_values(energy):
    api, _ = client(response({'retcode': 0, 'data': {'energy': energy}}))
    with pytest.raises(MiyousheError, match='格式'):
        api.notes(credentials(), Role('100000001', 'prod_gf_cn', '测试', '官服', 60), Event())


def test_network_http_bad_json_and_cancellation_are_explicit():
    for reply in (requests.Timeout('private'), response({}, status=429), response({}, status=302),
                  response({'retcode': '0', 'data': {}})):
        api, _ = client(reply)
        with pytest.raises(MiyousheError) as error:
            api.roles(credentials(), Event())
        assert 'private' not in str(error.value)
    cancel = Event()
    cancel.set()
    api, transport = client()
    with pytest.raises(MiyousheError) as error:
        api.create_qr(cancel)
    assert error.value.kind == 'cancelled'
    transport.assert_not_called()


@pytest.mark.parametrize('data', [
    {'status': 'Confirmed', 'user_info': ['private']},
    {'status': 'Confirmed', 'tokens': [{'token_type': [], 'token': 'private'}]},
    {'status': 'Confirmed', 'user_info': {'aid': '123456'}, 'cookies': ['ltoken=bad\r\nvalue']},
])
def test_malformed_confirmations_are_safe_protocol_failures(data):
    from zzz_od.miyoushe.models import QRLogin
    api, _ = client(response({'retcode': 0, 'data': data}))
    with pytest.raises(MiyousheError) as error:
        api.poll_qr(QRLogin('https://user.miyoushe.com/qr', 'demo', 'a' * 32), Event())
    assert error.value.kind == 'protocol'
    assert 'private' not in str(error.value)


def test_store_encrypted_atomic_isolated_and_delete(tmp_path):
    # 使用可逆的测试加密器，使断言独立于 Windows；真实 DPAPI 另有集成验证。
    store = MiyousheStore(tmp_path, protect=lambda b: bytes(x ^ 183 for x in b),
                          unprotect=lambda b: bytes(x ^ 183 for x in b))
    auth = credentials()
    role = Role('100000001', 'prod_gf_cn', '测试', '官服', 60)
    store.save(1, auth, [role], role.uid)
    assert store.load(1).selected_uid == role.uid
    assert store.load(2) is None
    assert b'v2_test-private' not in (tmp_path / '01.bin').read_bytes()
    store._protect = Mock(side_effect=OSError('private'))
    with pytest.raises(ValueError, match='保存'):
        store.save(1, auth, [role], role.uid)
    assert store.load(1).selected_uid == role.uid
    store.delete(1)
    assert store.load(1) is None
    with pytest.raises(ValueError):
        store.load(-1)


def test_official_fingerprint_is_validated_and_existing_credentials_are_preserved():
    api, transport = client(response({'retcode': 0, 'data': {'code': 200, 'device_fp': '0123456789abc'}}))
    original = credentials()
    prepared = api.prepare_notes_credentials(original, Event())
    assert prepared.device_fp == '0123456789abc'
    assert prepared.cookies == original.cookies and prepared.device_id == original.device_id
    assert prepared.uid == original.uid and prepared.device_fp_time > 0
    assert api.prepare_notes_credentials(prepared, Event()) is prepared
    transport.assert_called_once()
    call = transport.call_args
    assert call.args[1] == 'https://public-data-api.mihoyo.com/device-fp/api/getFp'
    assert 'Cookie' not in call.kwargs['headers']
    fields = json.loads(call.kwargs['json']['ext_fields'])
    assert set(fields) == {'oaid', 'board', 'brand', 'manufacturer', 'model', 'osVersion',
                           'sdkVersion', 'packageName', 'packageVersion'}
    assert 'private' not in json.dumps(call.kwargs['json'])


@pytest.mark.parametrize('data', [
    {'code': 500, 'device_fp': '0123456789abc'},
    {'code': 200, 'device_fp': 'bad\r\nvalue'},
    {'code': 200, 'device_fp': None},
    {'device_fp': '0123456789abc'},
])
def test_failed_fingerprint_never_accepts_an_echoed_seed(data):
    api, _ = client(response({'retcode': 0, 'data': data}))
    with pytest.raises(MiyousheError) as error:
        api.prepare_notes_credentials(credentials(), Event())
    assert error.value.kind == 'device_auth'


def test_notes_uses_persisted_fingerprint_and_consistent_headers():
    auth = replace(credentials(), device_fp='0123456789abc', device_fp_time=int(time.time()))
    api, transport = client(response({'retcode': 0, 'data': {'energy': {'progress': {'current': 120, 'max': 240}}}}))
    api.notes(auth, Role('100000001', 'prod_gf_cn', '测试', '官服', 60), Event())
    headers = transport.call_args.kwargs['headers']
    assert headers['x-rpc-device_fp'] == auth.device_fp
    assert headers['Referer'] == 'https://webstatic.mihoyo.com/'
    assert headers['x-rpc-app_version'] in headers['User-Agent']


def test_device_rejection_is_distinct_from_phone_verification():
    api, _ = client(response({'retcode': 10035, 'data': {}}))
    with pytest.raises(MiyousheError) as error:
        api.roles(credentials(), Event())
    assert error.value.kind == 'device_auth'
    assert '手机' not in str(error.value)


def test_fingerprint_is_saved_encrypted_and_device_retry_is_bounded(tmp_path):
    auth = credentials()
    prepared = replace(auth, device_fp='0123456789abc', device_fp_time=int(time.time()))
    renewed = replace(prepared, device_fp='abcdef0123456')
    api = Mock()
    api.prepare_notes_credentials.side_effect = [prepared, renewed]
    api.notes.side_effect = [MiyousheError('device_auth', '设备认证失败'),
                            MiyousheError('device_auth', '设备认证失败')]
    store = MiyousheStore(tmp_path)
    service = MiyousheService(store, api)
    service.bind(1, auth, [Role('100000001', 'prod_gf_cn', '测试', '官服', 60)])
    result = service.query(1, 'get_miyoushe_notes', {}, Event())
    assert result['state'] == 'device_auth'
    assert api.notes.call_count == api.prepare_notes_credentials.call_count == 2
    assert api.prepare_notes_credentials.call_args.kwargs['force'] is True
    restored = store.load(1)
    assert restored.auth.device_fp == renewed.device_fp
    assert restored.auth.cookies == auth.cookies
    assert 'device_fp' not in str(service.snapshot(1)) + str(result)
    assert renewed.device_fp.encode() not in (tmp_path / '01.bin').read_bytes()


def test_failed_device_issuance_keeps_original_login_and_stops_notes(tmp_path):
    api = Mock()
    api.prepare_notes_credentials.side_effect = MiyousheError('network', '认证服务暂不可用')
    store = MiyousheStore(tmp_path)
    service = MiyousheService(store, api)
    service.bind(1, credentials(), [Role('100000001', 'prod_gf_cn', '测试', '官服', 60)])
    original = (tmp_path / '01.bin').read_bytes()
    result = service.query(1, 'get_miyoushe_notes', {}, Event())
    assert result['state'] == 'network'
    assert (tmp_path / '01.bin').read_bytes() == original
    api.notes.assert_not_called()


def test_concurrent_query_is_rejected_and_late_device_result_cannot_restore_logout(tmp_path):
    entered, release = Event(), Event()
    def delayed(auth, cancel, *, force):
        entered.set()
        assert release.wait(3)
        return replace(auth, device_fp='0123456789abc', device_fp_time=int(time.time()))
    api = Mock()
    api.prepare_notes_credentials.side_effect = delayed
    store = MiyousheStore(tmp_path)
    service = MiyousheService(store, api)
    service.bind(1, credentials(), [Role('100000001', 'prod_gf_cn', '测试', '官服', 60)])
    results = []
    worker = Thread(target=lambda: results.append(service.query(1, 'get_miyoushe_notes', {}, Event())))
    worker.start()
    try:
        assert entered.wait(2)
        assert service.query(1, 'get_miyoushe_notes', {}, Event())['state'] == 'busy'
        service.logout(1)
    finally:
        release.set()
        worker.join(3)
    assert results[0]['state'] == 'cancelled'
    assert store.load(1) is None
    api.notes.assert_not_called()
