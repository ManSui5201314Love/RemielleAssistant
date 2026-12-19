import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QStackedWidget, QWidget
from qfluentwidgets import FluentIcon, MSFluentWindow, NavigationItemPosition

from one_dragon_qt.widgets.back_navigation_button import BackNavigationButton
from one_dragon_qt.widgets.pip_button import PipButton
from zzz_od.gui.widgets.remielle_navigation import (
    NAVIGATION_WIDTH,
    RemielleNavigationAction,
    RemielleNavigationInterface,
)


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def nav(app):
    window = QWidget()
    window.resize(1260, 820)
    window.stackedWidget = QStackedWidget(window)
    window.switchTo = Mock()
    ctx = SimpleNamespace(one_dragon_config=SimpleNamespace(
        current_active_instance=SimpleNamespace(name='测试账号')))
    widget = RemielleNavigationInterface(ctx, window)
    layout = QHBoxLayout(window)
    layout.addWidget(widget)
    layout.addWidget(window.stackedWidget, 1)
    window.navigationInterface = widget
    window.show()
    app.processEvents()
    yield widget
    window.close()


def test_fixed_expanded_width_and_refresh_account(nav):
    assert nav.width() == NAVIGATION_WIDTH
    assert nav.panel.width() == NAVIGATION_WIDTH
    nav.ctx.one_dragon_config.current_active_instance.name = '第二个账号'
    nav.refresh_account()
    assert nav.header.account_button.text() == '第二个账号'


def test_current_account_uses_bound_game_nickname_and_clears_on_switch(nav, tmp_path):
    from zzz_od.gui.services.miyoushe_controller import MiyousheController
    from zzz_od.miyoushe.models import Credentials, Role
    from zzz_od.miyoushe.service import MiyousheService
    from zzz_od.miyoushe.store import MiyousheStore

    nav.ctx.current_instance_idx = 0
    nav.ctx.one_dragon_config.current_active_instance.name = '01'
    service = MiyousheService(MiyousheStore(tmp_path), Mock())
    service.bind(0, Credentials('123456', 'a' * 32, {'ltuid': '123456', 'ltoken': 'test-only'}),
                 [Role('100000001', 'prod_gf_cn', '柚子控', '官服', 60)])
    controller = MiyousheController(service, 0)
    try:
        nav.set_miyoushe_controller(controller)
        assert nav.header.account_button.text() == '柚子控'
        nav.ctx.current_instance_idx = 1
        controller.account_changed(1)
        assert nav.header.account_button.text() == '未知'
        assert '柚子控' not in nav.header.account_button.toolTip()
    finally:
        controller.shutdown()


def test_search_filters_main_navigation_preserves_settings_and_hidden_developer(nav):
    nav.addItem('overview', FluentIcon.HOME, '总览', selectedIcon=FluentIcon.HOME_FILL)
    nav.addItem('tasks', FluentIcon.CHECKBOX, '任务')
    nav.addItem('developer', FluentIcon.CODE, '开发工具')
    nav.widget('developer').hide()
    nav.addItem('settings', FluentIcon.SETTING, '设置', position=NavigationItemPosition.BOTTOM)
    nav.header.search.setText('任务')
    assert nav.widget('overview').isHidden()
    assert not nav.widget('tasks').isHidden()
    assert not nav.widget('settings').isHidden()
    nav.header.search.setText('不存在的入口')
    assert not nav.header.empty_label.isHidden()
    nav.header.search.clear()
    assert not nav.widget('overview').isHidden()
    assert not nav.widget('tasks').isHidden()
    assert nav.widget('developer').isHidden()


def test_back_button_preserves_state_and_callback_exactly_once(nav):
    callback = Mock()
    original = BackNavigationButton(callback)
    nav.insertWidget(-1, 'back_nav_btn', original, original.on_click)
    wrapper = nav.widget('back_nav_btn')
    assert isinstance(wrapper, RemielleNavigationAction)
    assert wrapper.original is original
    original.set_active(True)
    assert wrapper.original.active
    QTest.mouseClick(original, Qt.MouseButton.LeftButton)
    callback.assert_called_once_with(True)


def test_account_card_opens_existing_account_page(nav):
    target = QWidget()
    target.setObjectName('app_accounts_interface')
    nav.window().stackedWidget.addWidget(target)
    nav.header.account_button.click()
    nav.window().switchTo.assert_called_once_with(target)


def test_pip_button_retains_toggle_and_dispose(nav):
    ctx = SimpleNamespace(pip_config=SimpleNamespace(enabled=False))
    original = PipButton(ctx)
    manager = Mock(is_active=False)
    manager.start.side_effect = lambda: setattr(manager, 'is_active', True)
    manager.stop.side_effect = lambda: setattr(manager, 'is_active', False)
    original._manager = manager
    nav.insertWidget(-1, 'pip_button', original, original.on_click)
    QTest.mouseClick(original, Qt.MouseButton.LeftButton)
    manager.start.assert_called_once_with()
    assert ctx.pip_config.enabled
    assert original.active
    QTest.mouseClick(nav.widget('pip_button').label, Qt.MouseButton.LeftButton)
    manager.stop.assert_called_once_with()
    assert not ctx.pip_config.enabled
    assert not original.active
    original.dispose()
    assert original._manager is None
    assert manager.stop.call_count == 2


def test_msfluent_add_subinterface_selected_icon_signature(nav):
    window = nav.window()
    window._onCurrentInterfaceChanged = Mock()
    window._updateStackedBackground = Mock()
    target = QWidget()
    target.setObjectName('task_page')
    result = MSFluentWindow.addSubInterface(window, target, FluentIcon.CHECKBOX, '任务',
                                          selectedIcon=FluentIcon.ACCEPT)
    assert result is nav.widget('task_page')
    assert window.stackedWidget.indexOf(target) >= 0


def test_rows_clear_previous_paint_and_keep_separate_geometry_after_filtering(nav, app):
    keys = ('overview', 'tasks', 'run', 'schedule', 'tools')
    for key, text in zip(keys, ('总览', '任务', '运行', '定时计划', '工具箱'), strict=True):
        nav.addItem(key, FluentIcon.HOME, text)
    for _ in range(3):
        for key in keys:
            nav.setCurrentItem(key)
        nav.header.search.setText('运行')
        app.processEvents()
        nav.header.search.clear()
        app.processEvents()
    rows = [nav.widget(key) for key in keys]
    assert all(not row.isHidden() for row in rows)
    assert all(not row.testAttribute(Qt.WidgetAttribute.WA_NoSystemBackground) for row in rows)
    for previous, current in zip(rows, rows[1:], strict=False):
        assert previous.geometry().bottom() < current.geometry().top()


def test_bottom_setting_alias_and_hidden_page_search(nav):
    visit, open_query = Mock(), Mock()
    nav.addItem('settings', FluentIcon.SETTING, '设置', visit, position=NavigationItemPosition.BOTTOM)
    nav.register_search('settings', lambda text: text == '分辨率', open_query)
    nav.addItem('hidden', FluentIcon.CODE, '隐藏工具')
    nav.widget('hidden').hide()
    nav.register_search('hidden', lambda text: True, Mock())
    nav.header.search.setText('设置')
    assert nav.header.empty_label.isHidden()
    QTest.keyClick(nav.header.search, Qt.Key.Key_Return)
    visit.assert_called_once()
    open_query.assert_not_called()
    nav.header.search.setText('分辨率')
    QTest.keyClick(nav.header.search, Qt.Key.Key_Return)
    open_query.assert_called_once_with('分辨率')
    assert not nav.header.search.text() and nav.widget('hidden').isHidden()
