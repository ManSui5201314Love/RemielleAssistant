"""战绩扩展使用官方响应形状；不使用真实账号和 Cookie。"""
import json
from threading import Event, Thread
from unittest.mock import Mock

import pytest

from zzz_od.miyoushe.client import MiyousheClient, MiyousheError
from zzz_od.miyoushe.models import Credentials, Role
from zzz_od.miyoushe.service import MiyousheService
from zzz_od.miyoushe.store import MiyousheStore

ROLE = Role('100000001', 'prod_gf_cn', '测试', '官服', 60)
AUTH = Credentials('123456', 'a' * 32, {'ltuid': '123456', 'ltoken': 'test-private'})


def response(data):
    value = Mock(status_code=200)
    value.cookies.get_dict.return_value = {}
    value.iter_content.return_value = [json.dumps({'retcode': 0, 'data': data}).encode()]
    return value


def test_profile_and_agents_are_validated_and_whitelisted():
    transport = Mock(side_effect=[response({'stats': {'active_days': 123, 'avatar_num': 2,
        'buddy_num': 3, 'achievement_count': 456, 'world_level_name': '传奇绳匠'}, 'cookie': 'private'}),
        response({'avatar_list': [{'id': 1011, 'name_mi18n': '安比', 'level': 60, 'rank': 2,
            'rarity': 'A', 'element_type': 203, 'avatar_profession': 2, 'cookie': 'private'}]})])
    api = MiyousheClient(transport)
    profile = api.record(AUTH, ROLE, Event(), 'profile')
    agents = api.record(AUTH, ROLE, Event(), 'agents')
    assert profile['active_days'] == 123 and profile['achievements'] == 456
    assert agents[0]['name'] == '安比' and agents[0]['rank'] == 2
    assert 'private' not in json.dumps([profile, agents])
    assert transport.call_args.args[1].endswith('/avatar/basic')
    assert transport.call_args.kwargs['params'] == {'role_id': ROLE.uid, 'server': ROLE.region}


@pytest.mark.parametrize('url', [
    'http://act-webstatic.mihoyo.com/icon.png',
    'https://act-webstatic.mihoyo.com.evil.invalid/icon.png',
    'https://private@act-webstatic.mihoyo.com/icon.png',
    'https://act-webstatic.mihoyo.com:8443/icon.png',
    'file:///C:/private.png',
    'https://act-webstatic.mihoyo.com/icon.png?cookie=private',
])
def test_remote_roster_images_do_not_accept_arbitrary_sources(url):
    from zzz_od.miyoushe.record_models import roster_data

    item = {'id': 1011, 'name_mi18n': '安比', 'level': 60, 'rank': 0, 'rarity': 'A',
            'role_square_url': url}
    assert 'icon_url' not in roster_data({'avatar_list': [item]})[0]


def test_roster_preserves_official_images_but_model_summary_omits_urls():
    from zzz_od.miyoushe.record_models import dashboard_for_model, roster_data

    url = 'https://act-webstatic.mihoyo.com/game_record/zzzv2/role_square_avatar/1011.png'
    art = 'https://act-webstatic.mihoyo.com/darkmatter/nap/portrait.png'
    rows = roster_data({'avatar_list': [{'id': 1011, 'name_mi18n': '安比', 'level': 60,
        'rank': 0, 'rarity': 'A', 'role_square_url': url, 'hollow_icon_path': art}]})
    assert rows[0]['icon_url'] == url and rows[0]['art_url'] == art
    result = {'sections': {'agents': {'ok': True, 'data': rows}}}
    compact = dashboard_for_model(result)
    assert 'icon_url' not in compact['sections']['agents']['data'][0]
    assert result['sections']['agents']['data'][0]['icon_url'] == url


@pytest.mark.parametrize('bad', [True, -1, None, 'bad'])
def test_bad_agent_levels_are_not_presented_as_zero(bad):
    api = MiyousheClient(Mock(return_value=response({'avatar_list': [
        {'id': 1011, 'name_mi18n': '安比', 'level': bad, 'rank': 0, 'rarity': 'A'}]})))
    with pytest.raises(MiyousheError, match='格式'):
        api.record(AUTH, ROLE, Event(), 'agents')


@pytest.mark.parametrize(('raw', 'expected'), [
    ('ITEM_TYPE_AVATAR', '代理人'), ('ITEM_TYPE_WEAPON', '音擎'),
    ('ITEM_TYPE_BANGBOO', '邦布'), ('音擎', '音擎'), ('NEW_UNKNOWN_TYPE', '未知'),
])
def test_gacha_wire_types_are_display_names_without_guessing_from_the_pool(raw, expected):
    from zzz_od.miyoushe.record_models import gacha_records

    item = dict(record_item(), item_type=raw)
    assert gacha_records({'gacha_item_list': [item]})[0]['item_type'] == expected


def record_item(identity='123'):
    return {'id': identity, 'item_id': '1011', 'item_name': '安比', 'rarity': 'A', 'item_type': '代理人',
            'date': {'year': 2026, 'month': 12, 'day': 1, 'hour': 12, 'minute': 0, 'second': 0}}


def test_gacha_uses_chronicle_uid_region_cursor_and_stops_at_end():
    transport = Mock(side_effect=[response({'gacha_item_list': [record_item()]}),
                                  response({'gacha_item_list': []})])
    api = MiyousheClient(transport)
    result = api.gacha(AUTH, ROLE, Event(), 'GACHA_TYPE_CHARACTER_UP')
    assert len(result['records']) == 1 and result['records'][0]['rarity'] == 'A'
    assert result['complete'] is True
    assert transport.call_args.args[1].endswith('/gacha_record')
    assert transport.call_args.kwargs['params'] == {'uid': ROLE.uid, 'region': ROLE.region,
        'gacha_type': 'GACHA_TYPE_CHARACTER_UP', 'end_id': '123'}


def test_repeated_gacha_cursor_does_not_loop_or_duplicate_records():
    transport = Mock(return_value=response({'gacha_item_list': [record_item()]}))
    result = MiyousheClient(transport).gacha(AUTH, ROLE, Event(), 'GACHA_TYPE_CHARACTER_UP')
    assert len(result['records']) == 1 and result['complete'] is False
    assert transport.call_count == 2


def test_all_dashboard_sections_failing_is_an_error_not_a_successful_empty_sync():
    api = MiyousheClient(Mock())
    api._record_request = Mock(side_effect=MiyousheError('rate_limited', '查询过于频繁'))
    with pytest.raises(MiyousheError, match='查询过于频繁'):
        api.dashboard(AUTH, ROLE, Event())


def test_model_dashboard_is_bounded_and_does_not_mutate_ui_snapshot():
    from copy import deepcopy

    from zzz_od.miyoushe.record_models import dashboard_for_model

    records = [{'id': str(i), 'rarity': 'S' if i % 20 == 0 else 'A'} for i in range(500)]
    result = {'ok': True, 'sections': {'gacha': {'ok': True, 'data': {'pools': {
        'GACHA_TYPE_CHARACTER_UP': {'ok': True, 'data': {'records': records, 'complete': False}}}}}}}
    before = deepcopy(result)
    compact = dashboard_for_model(result)
    pool = compact['sections']['gacha']['data']['pools']['GACHA_TYPE_CHARACTER_UP']['data']
    assert len(pool['records']) == 10
    assert pool['synced_count'] == 500 and pool['s_count'] == 25
    assert pool['complete'] is False and pool['records_truncated'] is True
    assert len(pool['recent_s_items']) == 5
    assert result == before


def dashboard():
    return {'sections': {'notes': {'ok': True, 'data': {'energy': {'current': 123, 'maximum': 240}}},
                         'agents': {'ok': True, 'data': [{'id': 1011, 'name': '安比', 'level': 60}]},
                         'gacha': {'ok': False, 'state': 'verification', 'error': '需要安全验证'}}}


def service(tmp_path):
    api = Mock()
    api.prepare_notes_credentials.side_effect = lambda auth, cancel, force=False: auth
    api.dashboard.return_value = dashboard()
    api.notes.return_value = {'energy': {'current': 9, 'maximum': 240}}
    result = MiyousheService(MiyousheStore(tmp_path), api)
    result.bind(1, AUTH, [ROLE])
    return result, api


def test_dashboard_partial_errors_share_notes_but_do_not_poison_other_cache(tmp_path):
    svc, api = service(tmp_path)
    result = svc.query(1, 'get_miyoushe_dashboard', {}, Event())
    assert result['ok'] is True
    assert result['sections']['gacha']['state'] == 'verification'
    assert svc.snapshot(1)['dashboard']['sections']['agents']['data'][0]['name'] == '安比'
    notes = svc.query(1, 'get_miyoushe_notes', {}, Event())
    assert notes['energy']['current'] == 123 and notes['cached']
    assert 'sections' not in notes
    api.notes.assert_not_called()
    assert svc.query(1, 'get_miyoushe_dashboard', {}, Event())['cached']
    api.dashboard.assert_called_once()


def test_dashboard_cancel_or_account_rebind_drops_all_late_sections(tmp_path):
    svc, api = service(tmp_path)
    entered, release = Event(), Event()
    def delayed(*args):
        entered.set()
        assert release.wait(3)
        return dashboard()
    api.dashboard.side_effect = delayed
    results = []
    worker = Thread(target=lambda: results.append(svc.query(1, 'get_miyoushe_dashboard', {}, Event())))
    worker.start()
    try:
        assert entered.wait(2)
        svc.logout(1)
    finally:
        release.set()
        worker.join(3)
    assert results[0]['state'] == 'cancelled'
    assert 'dashboard' not in svc.snapshot(1)


def test_notes_expiry_never_reverts_to_older_dashboard_or_answers_as_fresh(tmp_path):
    svc, api = service(tmp_path)
    svc.query(1, 'get_miyoushe_dashboard', {}, Event())
    svc.query(1, 'get_miyoushe_notes', {}, Event(), force=True)
    key = (1, 'get_miyoushe_notes')
    stamp, notes = svc._cache[key]
    version = svc.snapshot_version(1)
    svc._cache[key] = stamp - 65, notes
    assert svc.snapshot_version(1) != version
    snapshot = svc.snapshot(1)
    assert snapshot['notes']['energy']['current'] == 9
    assert snapshot['notes_stale'] and not snapshot['dashboard_stale']
    api.notes.side_effect = MiyousheError('network', '测试断网')
    assert not svc.query(1, 'get_miyoushe_notes', {}, Event())['ok']
    assert svc.snapshot(1)['notes_stale']
    assert 'notes' not in svc.query(1, 'get_miyoushe_account', {}, Event())
    api.notes.side_effect = None
    assert svc.query(1, 'get_miyoushe_notes', {}, Event())['cached'] is False
    assert not svc.snapshot(1)['notes_stale']


def test_external_role_replacement_cannot_reuse_other_roles_dashboard(tmp_path):
    svc, api = service(tmp_path)
    svc.query(1, 'get_miyoushe_dashboard', {}, Event())
    from dataclasses import replace
    other = replace(ROLE, uid='200000001', nickname='其他角色')
    svc.store.save(1, AUTH, [other], other.uid)
    snapshot = svc.snapshot(1)
    assert snapshot['selected_role']['nickname'] == '其他角色'
    assert 'dashboard' not in snapshot and 'notes' not in snapshot
    assert not svc.query(1, 'get_miyoushe_dashboard', {}, Event())['cached']
    assert api.dashboard.call_count == 2


def test_dashboard_failure_retains_old_snapshot_with_explicit_stale_state(tmp_path):
    svc, api = service(tmp_path)
    svc.query(1, 'get_miyoushe_dashboard', {}, Event())
    api.dashboard.side_effect = MiyousheError('network', '网络中断')
    assert svc.query(1, 'get_miyoushe_dashboard', {}, Event(), force=True)['state'] == 'network'
    snapshot = svc.snapshot(1)
    assert snapshot['dashboard']['sections']['agents']['data']
    assert snapshot['dashboard_stale'] is True
    assert svc.snapshot(2)['state'] == 'not_logged_in'
