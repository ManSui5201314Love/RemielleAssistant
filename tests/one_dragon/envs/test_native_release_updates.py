"""独立发行版使用完整安装包更新，模型仍走原资源下载，插件资源入口已移除。"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QApplication

from one_dragon.envs.update_service import UpdateService
from one_dragon_qt.services.resource_update_coordinator import ResourceUpdateCoordinator
from one_dragon_qt.view import resource_management_interface
from zzz_od.branding import APP_VERSION
from zzz_od.gui.app import AppWindow, CheckVersionRunner


def test_native_release_never_queries_nonexistent_launcher_asset() -> None:
    git = MagicMock()
    service = UpdateService(SimpleNamespace(launcher_update_enabled=False), MagicMock(), git)
    assert not service.is_launcher_update_available()
    git.get_latest_tag.assert_not_called()


def test_native_resource_checks_keep_models() -> None:
    app = QApplication.instance() or QApplication([])
    ctx = MagicMock()
    ctx.project_config.launcher_update_enabled = False
    coordinator = ResourceUpdateCoordinator(ctx, MagicMock(), MagicMock(), MagicMock())
    assert set(coordinator._resource_checks) == {'project_models'}
    coordinator._resource_checks['project_models'].check_update()
    ctx.model_config.needs_model_download.assert_called_once()
    ctx.update_service.is_launcher_update_available.assert_not_called()
    coordinator.deleteLater()
    app.processEvents()


def test_other_projects_keep_legacy_launcher_check() -> None:
    app = QApplication.instance() or QApplication([])
    ctx = MagicMock()
    ctx.project_config = SimpleNamespace()
    coordinator = ResourceUpdateCoordinator(ctx, MagicMock(), MagicMock(), MagicMock())
    assert set(coordinator._resource_checks) == {'launcher', 'project_models'}
    coordinator.deleteLater()
    app.processEvents()


@pytest.mark.parametrize('enabled', [False, True, None])
def test_resource_page_skips_legacy_launcher_but_keeps_models(monkeypatch, enabled: bool | None) -> None:
    # 仅替换视觉控件，调用真实资源页装配逻辑，禁止创建会启动联网线程的旧卡片。
    for name in ('SettingCardGroup', 'ComboBoxSettingCard', 'ExpandSettingCardGroup',
                 'TextSettingCard', 'SwitchSettingCard', 'PushButton'):
        monkeypatch.setattr(resource_management_interface, name, MagicMock())
    monkeypatch.setattr(resource_management_interface, 'build_resource_source_options', MagicMock())
    launcher = MagicMock()
    monkeypatch.setattr(resource_management_interface, 'LauncherDownloadCard', launcher)
    page = MagicMock()
    page.ctx.project_config = (SimpleNamespace() if enabled is None
                               else SimpleNamespace(launcher_update_enabled=enabled))
    resource_management_interface.ResourceManagementInterface._add_resource_content(page, MagicMock())
    if enabled is False:
        launcher.assert_not_called()
        assert page.launcher_opt is None
    else:
        launcher.assert_called_once_with(page.ctx)
        launcher.return_value.use_download_queue.assert_called_once()
    page._create_model_card.assert_called_once()
    page._add_model_resource_cards.assert_called_once_with(page.download_items_group)


@pytest.mark.parametrize('frozen', [True, False])
def test_native_header_reports_product_version_without_launcher_network(monkeypatch, frozen: bool) -> None:
    app = QApplication.instance() or QApplication([])
    ctx = MagicMock()
    ctx.project_config.launcher_update_enabled = False
    ctx.git_service.get_current_version.return_value = 'abc123'
    monkeypatch.setattr('zzz_od.gui.app.os_utils.run_in_exe', lambda: frozen)
    runner = CheckVersionRunner(ctx)
    versions = []
    runner.get.connect(versions.append)
    runner.run()
    expected_code = '' if frozen else 'abc123'
    expected_tag = '独立版' if frozen else '源码'
    assert versions == [(APP_VERSION, expected_code, expected_tag)]
    window = SimpleNamespace(ctx=ctx, titleBar=MagicMock())
    AppWindow._update_version(window, versions[0])
    window.titleBar.setVersion.assert_called_once_with(APP_VERSION)
    window.titleBar.launcherVersionButton.setVisible.assert_called_once_with(False)
    window.titleBar.codeVersionButton.setVisible.assert_called_once_with(not frozen)
    window.titleBar.setLaunchTag.assert_called_once_with(expected_tag)
    if frozen:
        ctx.git_service.get_current_version.assert_not_called()
    runner.deleteLater()
    app.processEvents()
