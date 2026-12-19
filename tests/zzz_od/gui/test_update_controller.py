"""更新检查异步、退出安全及更新交接；不联网、不启动安装器。"""
from __future__ import annotations

import hashlib
import json
import os
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import Theme, setTheme

from zzz_od.branding import APP_VERSION
from zzz_od.gui.services.update_controller import UpdateController
from zzz_od.update_service import REPOSITORY, ReleaseAsset, ReleaseInfo, UpdateError


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def updater(app, tmp_path):
    window = QWidget()
    env = Mock()
    env.is_personal_proxy = False
    env.get.return_value = APP_VERSION
    ctx = SimpleNamespace(env_config=env, run_context=SimpleNamespace(is_busy=False))
    service = Mock()
    controller = UpdateController(ctx, window, service=service, cache_dir=tmp_path / 'cache', frozen=True,
                                  installation_dir=tmp_path / 'installed')
    controller.installation_dir.mkdir()
    (controller.installation_dir / '.remielle-install.json').write_text(json.dumps({'app': 'RemielleAssistant'}))
    yield controller, service, window
    controller.shutdown()
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def future_release():
    data = b'installer'
    name = 'RemielleAssistant-Setup-0.99.0.exe'
    asset = ReleaseAsset(name, f'{REPOSITORY}/releases/download/v0.99.0/{name}', len(data), hashlib.sha256(data).hexdigest())
    return ReleaseInfo('0.99.0', '蕾米埃尔小助手', '这次，我把相伴的心意带到你的桌面。',
                       f'{REPOSITORY}/releases/tag/v0.99.0', '', asset)


def wait_idle(controller):
    for _ in range(200):
        QApplication.processEvents()
        if not controller.busy:
            return
        QTest.qWait(10)
    pytest.fail('后台更新工作未按期完成')


def test_startup_checks_once_per_launch_and_prompts_newer_release(updater):
    controller, service, _ = updater
    service.fetch_latest.return_value = future_release()
    controller.check_startup()
    controller.check_startup()
    wait_idle(controller)
    service.fetch_latest.assert_called_once()
    assert controller.dialog is not None
    assert controller.dialog.isVisible()
    assert '0.99.0' in controller.dialog.version_label.text()
    assert '相伴的心意' in controller.dialog.notes.toPlainText()
    assert controller.dialog.install_button.isEnabled()


def test_manual_network_failure_has_error_and_can_retry(updater):
    controller, service, _ = updater
    service.fetch_latest.side_effect = [UpdateError('网络未连接'), future_release()]
    notices = []
    controller.notice.connect(lambda title, message: notices.append(message))
    controller.check(manual=True)
    wait_idle(controller)
    assert '网络未连接' in controller.status
    assert notices and '网络未连接' in notices[-1]
    assert controller.dialog is None
    controller.check(manual=True)
    wait_idle(controller)
    assert controller.dialog is not None


def test_newly_installed_version_shows_local_remielle_notes_even_offline(updater):
    controller, service, _ = updater
    controller.ctx.env_config.get.return_value = '0.1.0'
    service.fetch_latest.side_effect = UpdateError('网络未连接')
    controller.check_startup()
    wait_idle(controller)
    assert controller.dialog is not None
    assert APP_VERSION in controller.dialog.version_label.text()
    assert '蕾米埃尔' in controller.dialog.notes.toPlainText()
    controller.ctx.env_config.update.assert_called_once_with('remielle_changelog_version', APP_VERSION)


def test_closing_window_cancels_worker_without_late_popup(updater):
    controller, service, _ = updater
    entered, release_worker = Event(), Event()

    def fetch(cancel):
        entered.set()
        assert release_worker.wait(2)
        return future_release()

    service.fetch_latest.side_effect = fetch
    controller.check_startup()
    assert entered.wait(2)
    controller.shutdown()
    assert controller._check_cancel.is_set()
    release_worker.set()
    QTest.qWait(30)
    QApplication.processEvents()
    assert controller.dialog is None


def test_verified_download_then_install_only_when_idle(updater, tmp_path, monkeypatch):
    controller, service, window = updater
    release = future_release()
    service.fetch_latest.return_value = release
    path = tmp_path / release.installer.name
    path.write_bytes(b'installer')
    service.download.return_value = path
    controller.check(manual=True)
    wait_idle(controller)
    controller.dialog.install_button.click()
    wait_idle(controller)
    assert '安装' in controller.dialog.install_button.text()
    launch = Mock()
    monkeypatch.setattr('zzz_od.gui.services.update_controller.subprocess.Popen', launch)
    controller.ctx.run_context.is_busy = True
    controller.install_download()
    launch.assert_not_called()
    assert '任务' in controller.dialog.status_label.text()
    controller.ctx.run_context.is_busy = False
    window.close = Mock(return_value=True)
    controller.install_download()
    wait_idle(controller)
    assert launch.call_count == 1
    command = launch.call_args.args[0]
    assert command[:3] == [str(path), '--upgrade-target', str(controller.installation_dir)]
    assert command[-2:] == ['--wait-for-pid', str(os.getpid())]
    window.close.assert_called_once()


def test_tampered_download_is_not_executed(updater, tmp_path, monkeypatch):
    controller, service, _ = updater
    release = future_release()
    path = tmp_path / release.installer.name
    path.write_bytes(b'tampered')
    service.fetch_latest.return_value = release
    controller.check(manual=True)
    wait_idle(controller)
    controller.downloaded_path = path
    controller.downloaded_release = release
    launch = Mock()
    monkeypatch.setattr('zzz_od.gui.services.update_controller.subprocess.Popen', launch)
    controller.install_download()
    wait_idle(controller)
    launch.assert_not_called()
    assert '校验失败' in controller.dialog.status_label.text()


def test_task_started_while_hashing_prevents_handoff_and_ui_stays_responsive(updater, tmp_path, monkeypatch):
    controller, service, _ = updater
    release = future_release()
    service.fetch_latest.return_value = release
    controller.check(manual=True)
    wait_idle(controller)
    controller.downloaded_path = tmp_path / release.installer.name
    controller.downloaded_release = release
    entered, finish = Event(), Event()

    def prepare(*args):
        entered.set()
        assert finish.wait(2)
        return ['verified.exe']

    monkeypatch.setattr('zzz_od.gui.services.update_controller.installer_command', prepare)
    launch = Mock()
    monkeypatch.setattr('zzz_od.gui.services.update_controller.subprocess.Popen', launch)
    controller.install_download()
    assert entered.wait(2)
    assert controller.busy
    assert controller.dialog.cancel_button.isEnabled()
    controller.ctx.run_context.is_busy = True
    finish.set()
    wait_idle(controller)
    launch.assert_not_called()
    assert '任务' in controller.dialog.status_label.text()


def test_cancel_install_validation_never_launches_installer(updater, tmp_path, monkeypatch):
    controller, service, _ = updater
    release = future_release()
    service.fetch_latest.return_value = release
    controller.check(manual=True)
    wait_idle(controller)
    controller.downloaded_path = tmp_path / release.installer.name
    controller.downloaded_release = release
    entered, finish = Event(), Event()

    def prepare(*args):
        entered.set()
        assert finish.wait(2)
        return ['verified.exe']

    monkeypatch.setattr('zzz_od.gui.services.update_controller.installer_command', prepare)
    launch = Mock()
    monkeypatch.setattr('zzz_od.gui.services.update_controller.subprocess.Popen', launch)
    controller.install_download()
    assert entered.wait(2)
    controller.dialog.cancel_button.click()
    finish.set()
    wait_idle(controller)
    launch.assert_not_called()
    assert '取消' in controller.dialog.status_label.text()


def test_source_mode_only_opens_own_release_page(updater):
    controller, service, _ = updater
    controller.frozen = False
    service.fetch_latest.return_value = future_release()
    controller.check(manual=True)
    wait_idle(controller)
    assert not controller.dialog.install_button.isEnabled()
    assert '源码' in controller.dialog.status_label.text()


def test_current_notes_dialog_renders_both_themes(updater, app):
    controller, _, _ = updater
    for theme in (Theme.LIGHT, Theme.DARK):
        setTheme(theme)
        controller.show_current_notes()
        app.processEvents()
        assert not controller.dialog.grab().isNull()
        assert not controller.dialog.install_button.isVisible()
        assert '蕾米埃尔' in controller.dialog.notes.toPlainText()
