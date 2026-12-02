"""自有安装向导的损坏包反馈、退出和启动失败处理。"""
import os
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication

from zzz_od.installer import setup


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    widget = setup.RemielleSetupWindow()
    yield widget
    widget.close()
    app.processEvents()


def test_corrupt_archive_reports_failure_instead_of_leaving_install_busy(window, monkeypatch, tmp_path):
    archive = tmp_path / 'bad.zip'
    archive.write_bytes(b'not a zip')
    manifest = {'app': 'RemielleAssistant', 'version': '0.25.0', 'files': {
        'app.exe': {'size': 3, 'sha256': '0' * 64}}}
    monkeypatch.setattr(setup, 'payload_files', lambda: (archive, manifest))
    worker = setup.InstallWorker(tmp_path / 'app', window)
    result = QSignalSpy(worker.result)
    worker.run()
    assert result.count() == 1
    assert result.at(0)[0] is False
    assert '安装失败' in result.at(0)[1]
    assert not (tmp_path / 'app').exists()


def test_launch_failure_keeps_installer_open_with_error(window, monkeypatch):
    window.installed = Path('C:/RemielleTest')
    monkeypatch.setattr(setup.os, 'startfile', Mock(side_effect=PermissionError('未批准启动')))
    window.start_or_launch()
    assert '启动失败' in window.status.text()
    assert window.installed == Path('C:/RemielleTest')


def test_retry_waits_until_old_worker_has_finished(window):
    window.install_button.setEnabled(False)
    window.install_finished(False, '校验失败')
    assert not window.install_button.isEnabled()
    window.worker_stopped()
    assert window.install_button.isEnabled()
    assert window.install_button.text() == '重试安装'


def test_empty_directory_input_is_rejected_before_worker_starts(window, monkeypatch):
    window.directory.clear()
    payload = Mock()
    monkeypatch.setattr(setup, 'payload_files', payload)
    window.start_or_launch()
    assert window.worker is None
    assert window.status.text() == '请选择安装目录'
    payload.assert_not_called()
