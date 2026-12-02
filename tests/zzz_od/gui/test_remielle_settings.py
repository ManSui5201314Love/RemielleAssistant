"""分类搜索只改变显示，不写配置、不泄露条件隐藏项。"""
import os
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication, QVBoxLayout
from qfluentwidgets import FluentIcon, SettingCard, SettingCardGroup

from one_dragon_qt.widgets.base_interface import BaseInterface
from zzz_od.gui.view.setting.app_setting_interface import AppSettingInterface


class FakePage(BaseInterface):
    def __init__(self, index):
        super().__init__(f'settings_{index}', '设置', FluentIcon.SETTING)
        self.layout = QVBoxLayout(self)
        self.group = SettingCardGroup('分组', self)
        self.normal = SettingCard(FluentIcon.SETTING, f'普通设置 {index}', parent=self.group)
        self.hidden = SettingCard(FluentIcon.SETTING, '隐藏开发选项', parent=self.group)
        self.group.addSettingCard(self.normal)
        self.group.addSettingCard(self.hidden)
        self.hidden.hide()
        self.layout.addWidget(self.group)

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
    assert current.normal.isHidden()
    assert not page.empty_label.isHidden()
    page.search.clear()
    assert current.hidden.isHidden()
    assert not current.normal.isHidden()


def test_category_switch_restores_previous_page_and_filters_current_page(page):
    previous = page.stacked_widget.currentWidget()
    page.search.setText('普通设置 1')
    assert previous.normal.isHidden()
    page.categories.setCurrentRow(1)
    assert not previous.normal.isHidden()
    current = page.stacked_widget.currentWidget()
    assert not current.normal.isHidden()
    assert page.empty_label.isHidden()
    page.search.clear()
    assert current.hidden.isHidden()


def test_hidden_group_cannot_be_revealed_by_search(page):
    current = page.stacked_widget.currentWidget()
    current.group.hide()
    page.search.setText('普通设置')
    assert current.group.isHidden()
    assert not page.empty_label.isHidden()
    page.search.clear()
    assert current.group.isHidden()
