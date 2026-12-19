"""分类搜索只改变显示，不写配置、不泄露条件隐藏项。"""
import os
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout
from qfluentwidgets import FluentIcon, SettingCard, SettingCardGroup

from one_dragon_qt.widgets.base_interface import BaseInterface
from one_dragon_qt.widgets.setting_card.expand_setting_card_group import (
    ExpandSettingCardGroup,
)
from zzz_od.gui.view.setting.app_setting_interface import AppSettingInterface


class FakePage(BaseInterface):
    def __init__(self, index):
        super().__init__(f'settings_{index}', '设置', FluentIcon.SETTING)
        layout = QVBoxLayout(self)
        self.group = SettingCardGroup('分组', self)
        self.normal = SettingCard(FluentIcon.SETTING, f'普通设置 {index}', parent=self.group)
        self.hidden = SettingCard(FluentIcon.SETTING, '隐藏开发选项', parent=self.group)
        self.group.addSettingCard(self.normal)
        self.group.addSettingCard(self.hidden)
        self.hidden.hide()
        layout.addWidget(self.group)

    def on_interface_shown(self):
        pass


class SettingsForTest(AppSettingInterface):
    def create_sub_interface(self):
        for index in range(4):
            self.add_sub_interface(FakePage(index))


@pytest.fixture
def page():
    app = QApplication.instance() or QApplication([])
    context = Mock()
    widget = SettingsForTest(context)
    widget.show()
    widget.on_interface_shown()
    app.processEvents()
    yield widget
    context.assert_not_called()
    assert context.mock_calls == []
    widget.close()
    app.processEvents()


def test_search_and_clear_restore_cards_without_revealing_hidden_options(page):
    current = page.stacked_widget.currentWidget()
    page.search.setText('隐藏开发选项')
    assert current.hidden.isHidden()
    assert not current.normal.isVisible() and page.results.count() == 0
    assert not page.empty_label.isHidden()
    page.search.clear()
    assert current.hidden.isHidden()
    assert not current.normal.isHidden()


def test_category_switch_restores_previous_page_and_filters_current_page(page):
    previous = page.stacked_widget.currentWidget()
    page.search.setText('普通设置 1')
    assert not previous.normal.isVisible()
    assert page.results.count() == 1
    page.categories.setCurrentRow(1)
    assert not previous.normal.isHidden()
    current = page.stacked_widget.currentWidget()
    assert not current.normal.isHidden()
    assert not page.search.text() and page.results_view.isHidden()
    page.search.clear()
    assert current.hidden.isHidden()


def test_hidden_group_cannot_be_revealed_by_search(page):
    current = page.stacked_widget.currentWidget()
    current.group.hide()
    page.search.setText('普通设置 0')
    assert current.group.isHidden()
    assert not page.empty_label.isHidden()
    page.search.clear()
    assert current.group.isHidden()


def test_search_across_categories_with_keyboard_and_escape(page):
    page.search.setFocus()
    page.search.setText('普通设置')
    assert page.results.count() == 4
    QTest.keyClick(page.search, Qt.Key.Key_Down)
    QTest.keyClick(page.search, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert page.stacked_widget.currentIndex() == page.categories.currentRow() == page.picker.currentIndex() == 1
    row = page.stacked_widget.currentWidget().normal
    assert row.property('located') and row.isVisible() and not page.search.text()
    page.search.setText('普通设置 2')
    QTest.keyClick(page.search, Qt.Key.Key_Escape)
    assert not row.property('located') and not page.search.text()
    assert page.stacked_widget.currentIndex() == 1


def test_search_expands_nested_match_and_ignores_control_values(page):
    other = page.stacked_widget.widget(3)
    group = ExpandSettingCardGroup(FluentIcon.SETTING, '启动参数')
    size = SettingCard(FluentIcon.SETTING, '窗口尺寸', '不应索引的配置值')
    group.addSettingCard(size)
    other.group.addSettingCard(group)
    page.search.setText('不应索引的配置值')
    assert not page.results.count()
    page.search.setText('分辨率')
    assert page.results.count() == 1 and not group.isExpand
    QTest.keyClick(page.search, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert page.stacked_widget.currentWidget() is other and group.isExpand
    assert size.property('located') and size.isVisible()


def test_explicitly_hidden_result_cannot_be_opened_mid_search(page):
    card = page.stacked_widget.currentWidget().normal
    page.show_info_bar = Mock()
    page.search.setText('普通设置 0')
    card.hide()
    QTest.keyClick(page.search, Qt.Key.Key_Return)
    assert card.isHidden() and not card.property('located')
    page.show_info_bar.assert_called_once()


def test_early_notification_settings_have_channels_and_cannot_send_to_separator(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from one_dragon.base.push.push_service import PushService
    from one_dragon.utils import os_utils
    from one_dragon_qt.view.setting.setting_push_interface import SettingPushInterface

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(os_utils, 'get_work_dir', lambda: str(tmp_path))
    ctx = SimpleNamespace(notify_config=SimpleNamespace(title='测试'), env_config=SimpleNamespace(personal_proxy=''))
    ctx.push_service = PushService(ctx)
    ctx.push_service.push = Mock()
    widget = SettingPushInterface(ctx)
    try:
        assert not ctx.push_service.channels
        widget.on_interface_shown()
        selector = widget.notification_method_opt.combo_box
        assert selector.count() == len(ctx.push_service.channels) > 0
        assert selector.currentData() == 'SMTP' and widget.push_channel_cards['SMTP']
        separator = selector.findData('FAKE')
        assert separator >= 0 and not selector.items[separator].isEnabled
        widget._start_test_push = Mock()
        widget._show_error_message = Mock()
        selector.setCurrentIndex(separator)
        widget._send_test_message()
        widget._show_error_message.assert_called_once()
        widget._start_test_push.assert_not_called()
        ctx.push_service.push.assert_not_called()
    finally:
        widget.close()
        ctx.push_service.after_app_shutdown()
        app.processEvents()
