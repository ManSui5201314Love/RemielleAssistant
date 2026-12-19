from pathlib import Path

from zzz_od.installer.windows_integration import read_install_options


def test_new_options(tmp_path: Path) -> None:
    assert read_install_options(tmp_path) == (False, True)

def test_apply_options_builds_current_user_task(tmp_path, monkeypatch):
    from zzz_od.installer import windows_integration as integration
    (tmp_path / 'RemielleAssistant.exe').touch()
    scripts = []
    monkeypatch.setattr(integration, '_powershell', scripts.append)
    integration.apply_install_options(tmp_path, True, True)
    assert '-RunLevel Highest' in scripts[0]
    assert "GetFolderPath('DesktopDirectory')" in scripts[0]
    assert integration.read_install_options(tmp_path) == (True, True)
    integration.apply_install_options(tmp_path, False, False)
    assert 'Unregister-ScheduledTask' in scripts[1]
    assert '$shortcut.TargetPath -eq $exe' in scripts[1]
    assert integration.read_install_options(tmp_path) == (False, False)


def test_failure_preserves_previous_options(tmp_path, monkeypatch):
    import pytest

    from zzz_od.installer import windows_integration as integration
    (tmp_path / 'RemielleAssistant.exe').touch()
    def fail(script):
        raise OSError('denied')
    monkeypatch.setattr(integration, '_powershell', fail)
    with pytest.raises(OSError, match='denied'):
        integration.apply_install_options(tmp_path, True, False)
    assert integration.read_install_options(tmp_path) == (False, True)

def test_upgrade_wait_does_not_install(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from zzz_od.installer import setup
    app = QApplication.instance() or QApplication([])
    class Waiter:
        done = False
        closed = False
        def __init__(self, pid):
            assert pid == 123
        def exited(self):
            return self.done
        def close(self):
            self.closed = True
    monkeypatch.setattr(setup, 'ProcessExitWaiter', Waiter)
    window = setup.RemielleSetupWindow()
    window.wait_for_process(123)
    assert not window.install_button.isEnabled()
    window.poll_process()
    assert window.worker is None
    window.wait_started -= 61
    window.poll_process()
    assert window.wait_pending
    assert '超时' in window.status.text()
    window.start_or_launch()
    window.waiter.done = True
    window.poll_process()
    assert window.install_button.isEnabled()
    assert window.worker is None
    window.close()
    app.processEvents()


def test_options_worker_reports_failure(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication, QDialog

    from zzz_od.installer import setup
    app = QApplication.instance() or QApplication([])
    def fail(*args):
        raise OSError('access denied')
    monkeypatch.setattr(setup, 'apply_install_options', fail)
    parent = QDialog()
    worker = setup.OptionsWorker(tmp_path, True, True, parent)
    results = []
    worker.result.connect(lambda ok, message: results.append((ok, message)))
    worker.run()
    assert results == [(False, 'access denied')]
    parent.close()
    app.processEvents()

def test_cli_reports_installed_options_failed(monkeypatch, tmp_path):
    import json

    from zzz_od.installer import setup
    monkeypatch.setattr(setup, 'payload_files', lambda: (tmp_path / 'payload.zip', {'files': []}))
    monkeypatch.setattr(setup, 'install_package', lambda *args: tmp_path)
    def fail(*args):
        raise OSError('denied')
    monkeypatch.setattr(setup, 'apply_install_options', fail)
    report = tmp_path / 'report.json'
    monkeypatch.setattr(setup.sys, 'argv', ['setup', '--install-to', str(tmp_path), '--autostart', '--report', str(report)])
    assert setup.main() == 1
    result = json.loads(report.read_text(encoding='utf-8'))
    assert result['installed'] is True
    assert result['options_success'] is False
    assert result['error'] == 'denied'

def test_options_failure_allows_unchecking(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from zzz_od.installer import setup
    app = QApplication.instance() or QApplication([])
    window = setup.RemielleSetupWindow()
    window.autostart.setEnabled(False)
    window.desktop_shortcut.setEnabled(False)
    window.install_button.setEnabled(False)
    window.options_finished(False, 'denied')
    assert window.autostart.isEnabled()
    assert window.desktop_shortcut.isEnabled()
    assert not window.install_button.isEnabled()
    assert '以管理员身份运行' in window.status.text()
    window.close()
    app.processEvents()


def test_invalid_pid_rejected_without_system_call():
    import pytest

    from zzz_od.installer.windows_integration import ProcessExitWaiter
    for pid in (0, -1):
        with pytest.raises(OSError, match='正整数'):
            ProcessExitWaiter(pid)


def test_shortcut_conflict_checked_before_task(tmp_path, monkeypatch):
    from zzz_od.installer import windows_integration as integration
    (tmp_path / 'RemielleAssistant.exe').touch()
    scripts = []
    monkeypatch.setattr(integration, '_powershell', scripts.append)
    integration.apply_install_options(tmp_path, True, True)
    assert scripts[0].index('桌面同名快捷方式') < scripts[0].index('Register-ScheduledTask')

def test_options_replace_failure_preserves_old_file(tmp_path, monkeypatch):
    import pytest

    from zzz_od.installer import windows_integration as integration
    (tmp_path / 'RemielleAssistant.exe').touch()
    original = '{"autostart": false, "desktop_shortcut": true}'
    (tmp_path / integration.OPTIONS_FILE).write_text(original, encoding='utf-8')
    monkeypatch.setattr(integration, '_powershell', lambda script: None)
    def fail(*args):
        raise OSError('replace denied')
    monkeypatch.setattr(integration.os, 'replace', fail)
    with pytest.raises(OSError, match='replace denied'):
        integration.apply_install_options(tmp_path, True, False)
    assert (tmp_path / integration.OPTIONS_FILE).read_text(encoding='utf-8') == original
    assert not list(tmp_path.glob('.remielle-options-*.tmp'))
