"""扫码控制器的账号切换、取消、保存失败与共享查询回归。"""
import os
import time
from threading import Event, Thread
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from zzz_od.gui.services.miyoushe_controller import MiyousheController
from zzz_od.miyoushe.client import MiyousheError
from zzz_od.miyoushe.models import Credentials, QRLogin, Role
from zzz_od.miyoushe.service import MiyousheService
from zzz_od.miyoushe.store import MiyousheStore


@pytest.fixture
def setup(tmp_path):
    app = QApplication.instance() or QApplication([])
    store = MiyousheStore(tmp_path)
    api = Mock()
    service = MiyousheService(store, api)
    controller = MiyousheController(service, 1)
    yield app, controller, service, api
    controller.shutdown()
    app.processEvents()


def until(app, predicate):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        QTest.qWait(5)
    assert predicate()


def prepare(api, multi=False):
    auth = Credentials('123456', 'a' * 32, {'ltuid': '123456', 'ltoken': 'private-session'})
    roles = [Role('100000001', 'prod_gf_cn', '共犯', '官服', 60)]
    if multi:
        roles.append(Role('200000001', 'prod_qd_cn', '共犯二', '渠道服', 50))
    api.create_qr.return_value = QRLogin('https://user.miyoushe.com/qr?ticket=private', 'private', 'a' * 32)
    api.poll_qr.return_value = ('confirmed', auth)
    api.roles.return_value = roles
    api.notes.return_value = {'energy': {'current': 180, 'maximum': 240}}
    api.prepare_notes_credentials.side_effect = lambda auth, cancel, force=False: auth
    return auth, roles


def test_home_sync_shares_snapshot_and_does_not_query_again_while_fresh(setup):
    app, controller, service, api = setup
    auth, roles = prepare(api)
    service.bind(1, auth, roles)
    api.dashboard.return_value = {'sections': {
        'notes': {'ok': True, 'data': {'energy': {'current': 180, 'maximum': 240}}},
        'agents': {'ok': False, 'state': 'verification', 'error': '需要验证'}}}
    controller.reload()
    assert controller.ensure_dashboard()
    assert not controller.ensure_dashboard()
    until(app, lambda: not controller.busy)
    assert controller.notes['energy']['current'] == 180
    assert controller.dashboard['sections']['agents']['error'] == '需要验证'
    assert not controller.ensure_dashboard()
    api.dashboard.assert_called_once()
    assert service.query(1, 'get_miyoushe_notes', {}, Event())['cached']
    api.notes.assert_not_called()
    controller.account_changed(2)
    assert not controller.dashboard and not controller.notes


def test_idle_home_does_not_decrypt_or_copy_dashboard_per_tick(setup):
    app, controller, service, api = setup
    auth, roles = prepare(api)
    service.bind(1, auth, roles)
    api.dashboard.return_value = {'sections': {'agents': {'ok': True, 'data': []}}}
    controller.reload()
    assert controller.ensure_dashboard()
    until(app, lambda: not controller.busy)
    service.store.load = Mock(wraps=service.store.load)
    before = controller.snapshot
    for _ in range(30):
        assert not controller.ensure_dashboard()
    assert controller.snapshot is before
    service.store.load.assert_not_called()
    api.dashboard.assert_called_once()


def test_external_unbind_clears_home_without_query_or_stale_role(setup):
    app, controller, service, api = setup
    auth, roles = prepare(api)
    service.bind(1, auth, roles)
    api.dashboard.return_value = {'sections': {'notes': {'ok': True, 'data': {'scratch_card': 'pending'}}}}
    controller.reload()
    assert controller.ensure_dashboard()
    until(app, lambda: not controller.busy)
    service.store.delete(1)
    assert not controller.ensure_dashboard()
    assert not controller.notes and not controller.dashboard
    assert controller.snapshot['state'] == controller.state == 'not_logged_in'
    api.dashboard.assert_called_once()


def test_failed_home_auto_sync_is_throttled_but_manual_retry_is_available(setup):
    app, controller, service, api = setup
    auth, roles = prepare(api)
    service.bind(1, auth, roles)
    api.dashboard.side_effect = MiyousheError('network', '网络暂不可用')
    controller.reload()
    assert controller.ensure_dashboard()
    until(app, lambda: not controller.busy)
    assert controller.state == 'network'
    assert not controller.ensure_dashboard()
    api.dashboard.assert_called_once()
    assert controller.refresh_dashboard()
    until(app, lambda: not controller.busy)
    assert api.dashboard.call_count == 2


def test_login_select_refresh_restart_and_logout(setup):
    app, controller, service, api = setup
    prepare(api, multi=True)
    assert controller.start_login()
    until(app, lambda: not controller.busy)
    assert controller.state == 'role_required'
    assert service.query(1, 'get_miyoushe_notes', {}, Event())['state'] == 'role_required'
    assert controller.select_role('200000001')
    assert controller.refresh_notes()
    until(app, lambda: not controller.busy)
    assert controller.notes['energy']['current'] == 180
    result = service.query(1, 'get_miyoushe_notes', {}, Event())
    assert result['cached'] is True and result['role']['uid'] == '200000001'
    assert 'private-session' not in str(result)
    api.notes.assert_called_once()
    restored = MiyousheController(MiyousheService(service.store, api), 1)
    try:
        assert restored.snapshot['selected_role']['uid'] == '200000001'
    finally:
        restored.shutdown()
    assert controller.logout()
    assert service.query(1, 'get_miyoushe_notes', {}, Event())['state'] == 'not_logged_in'
    assert service.query(2, 'get_miyoushe_account', {}, Event())['state'] == 'not_logged_in'


def test_logout_during_query_discards_result_and_cannot_restore_binding(setup):
    app, controller, service, api = setup
    auth, roles = prepare(api)
    service.bind(1, auth, roles)
    entered, release = Event(), Event()
    def delayed(*args):
        entered.set()
        release.wait(3)
        return {'energy': {'current': 180, 'maximum': 240}}
    api.notes.side_effect = delayed
    results = []
    thread = Thread(target=lambda: results.append(service.query(1, 'get_miyoushe_notes', {}, Event())))
    thread.start()
    until(app, entered.is_set)
    controller.logout()
    release.set()
    thread.join(3)
    assert results[0]['state'] == 'cancelled'
    assert service.snapshot(1)['state'] == 'not_logged_in'
    assert 'notes' not in service.snapshot(1)


@pytest.mark.parametrize('action', ['cancel', 'account_changed', 'shutdown'])
def test_late_confirmation_never_saves_binding(setup, action):
    app, controller, service, api = setup
    _, roles = prepare(api)
    entered, release = Event(), Event()
    def roles_late(auth, cancel):
        entered.set()
        release.wait(3)
        return roles
    api.roles.side_effect = roles_late
    controller.start_login()
    until(app, entered.is_set)
    if action == 'account_changed':
        controller.account_changed(2)
    else:
        getattr(controller, action)()
    release.set()
    until(app, lambda: not controller.busy)
    assert service.store.load(1) is None
    assert service.store.load(2) is None
    assert controller.qr_url == ''


def test_expired_login_and_network_failure_preserve_saved_binding(setup):
    app, controller, service, api = setup
    auth, roles = prepare(api)
    service.bind(1, auth, roles)
    controller.reload()
    api.notes.side_effect = MiyousheError('expired', '米游社登录已失效，请重新扫码')
    controller.refresh_notes()
    until(app, lambda: not controller.busy)
    assert controller.state == 'expired' and not controller.notes
    assert service.store.load(1) is not None
    assert service.query(1, 'get_miyoushe_notes', {}, Event())['state'] == 'expired'
    api.create_qr.side_effect = MiyousheError('network', '连接米游社超时')
    controller.start_login()
    until(app, lambda: not controller.busy)
    assert service.store.load(1) is not None
    assert '超时' in controller.status_text


def test_bad_tool_arguments_do_not_query_or_expose_other_account(setup):
    _, _, service, api = setup
    auth, roles = prepare(api)
    service.bind(1, auth, roles)
    result = service.query(1, 'get_miyoushe_notes', {'account': 2}, Event())
    assert result['ok'] is False
    api.notes.assert_not_called()
    with pytest.raises(ValueError):
        service.select_role(1, '299999999')


def test_saving_confirmed_session_fails_visibly_and_keeps_previous_binding(setup):
    app, controller, service, api = setup
    auth, roles = prepare(api)
    service.bind(1, auth, roles)
    original = service.store.load(1)
    service.store.save = Mock(side_effect=ValueError('凭据保存失败'))
    controller.start_login()
    until(app, lambda: not controller.busy)
    assert controller.state == 'error' and '保存失败' in controller.status_text
    assert service.store.load(1).auth.uid == original.auth.uid
