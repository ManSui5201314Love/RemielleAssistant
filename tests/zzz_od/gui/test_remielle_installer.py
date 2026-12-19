"""安装外壳沿用原事件、进度和高级步骤；不执行安装或联网检查。"""
import os
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, qconfig, setTheme

from one_dragon.base.operation.one_dragon_env_context import OneDragonEnvContext
from one_dragon.utils.log_utils import log
from one_dragon_qt.widgets.install_card.base_install_card import BaseInstallCard
from zzz_od.branding import APP_TITLE
from zzz_od.gui.view.installer.remielle_directory_picker import (
    RemielleDirectoryPickerWindow,
)
from zzz_od.gui.zzz_installer_window import ZInstallerWindow


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def installer(app, monkeypatch, tmp_path):
    monkeypatch.setattr(BaseInstallCard, 'check_and_update_display', Mock())
    ctx = OneDragonEnvContext()
    ctx.env_config.file_path = str(tmp_path / 'env.yml')
    ctx.env_config._write_file_path = ctx.env_config.file_path
    ctx.env_config.init_system_proxy = Mock()
    window = ZInstallerWindow(ctx, '旧标题')
    yield window
    page = window.main_installer_interface
    if page._init:
        page.log_update_timer.stop()
        log.removeHandler(page.log_receiver)
    window.close()
    app.processEvents()


def test_product_installer_keeps_one_click_progress_and_completion(installer, app):
    assert installer.windowTitle() == f'{APP_TITLE} · 安装'
    assert installer.background.isVisible()
    source = installer.source_config_interface
    repository = 'https://github.com/ManSui5201314Love/RemielleAssistant'
    assert source.help_btn.getUrl().toString() == f'{repository}/blob/main/docs/USER_GUIDE.md'
    assert source.github_btn.getUrl().toString() == repository
    assert source.feedback_btn.getUrl().toString() == f'{repository}/issues'
    installer.source_config_interface.confirm_btn.click()
    page = installer.main_installer_interface
    assert installer.stackedWidget.currentWidget() is page
    app.processEvents()
    assert '蕾米埃尔' in page.install_btn.text()
    assert page.install_btn.isVisible()
    page.all_opt.install_all = Mock()
    page.install_btn.click()
    page.all_opt.install_all.assert_called_once_with(page.update_progress_ring)
    assert page._installing
    page.update_progress_ring(0.42, '正在准备组件')
    assert page.progress_ring.value() == 42
    assert page.progress_label.text() == '正在准备组件'
    original_theme = qconfig.theme
    try:
        for theme in (Theme.LIGHT, Theme.DARK):
            setTheme(theme)
            app.processEvents()
            assert not installer.grab().isNull()
            assert page._installing
            assert page.progress_ring.value() == 42
            assert page.progress_label.text() == '正在准备组件'
            page.all_opt.install_all.assert_called_once()
    finally:
        setTheme(original_theme)
    page.launch_application = Mock()
    page.on_install_done(True)
    assert page.install_btn.isVisible()
    assert not page._installing
    page.install_btn.click()
    page.launch_application.assert_called_once_with()


def test_custom_steps_use_same_install_cards_and_return_to_new_home(installer):
    installer.source_config_interface.confirm_btn.click()
    page = installer.main_installer_interface
    page.advanced_btn.click()
    assert page.is_advanced_mode
    assert page.main_stack.currentWidget() is page.advanced_widget
    assert page.install_steps[0].install_cards == [page.code_opt]
    page.show_quick()
    assert page.main_stack.currentWidget() is page.basic_widget


def test_directory_page_preserves_no_path_guard_and_progress(app):
    window = RemielleDirectoryPickerWindow()
    page = window.picker_interface
    assert window.windowTitle() == f'{APP_TITLE} · 安装'
    assert window.background.isVisible()
    assert window.titleBar.objectName() == 'TitleBar'
    assert window.titleBar.isVisible()
    assert not page.confirm_btn.isEnabled()
    page._on_confirm_clicked()
    assert page._runner is None
    page._on_unpack_progress(3, 10)
    assert page.progress_bar.value() == 3
    assert page.progress_bar.maximum() == 10
    # 关闭测试窗口不结束共享 QApplication，也不进行文件搬运。
    window.selected_directory = 'offline-preview'
    window.close()


@pytest.mark.parametrize(('locale_name', 'expected'), [('zh_CN', 'zh'), ('zh_TW', 'zh'), ('en_US', 'en')])
def test_picker_language_follows_system_locale(monkeypatch, locale_name, expected):
    from PySide6.QtCore import QLocale

    from one_dragon_qt.app.directory_picker import DirectoryPickerTranslator

    monkeypatch.setattr(QLocale, 'system', lambda: QLocale(locale_name))
    assert DirectoryPickerTranslator.detect_language() == expected
