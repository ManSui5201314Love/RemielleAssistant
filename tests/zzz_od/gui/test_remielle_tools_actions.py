import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QBoxLayout, QWidget

from zzz_od.gui.view.remielle_tools_interface import RemielleToolsInterface


def test_tools_actions_and_narrow_layout():
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    host.update_controller = SimpleNamespace(check=Mock(), show_current_notes=Mock())
    host.desktop_pet_manager = SimpleNamespace(show_pet=Mock())
    page = RemielleToolsInterface(SimpleNamespace(env_config=SimpleNamespace(developer_mode=False)), host)
    page.resize(460, 900)
    host.show()
    page.show()
    app.processEvents()
    assert page._assistant_actions.direction() == QBoxLayout.Direction.TopToBottom
    for button in (page.check_update_button, page.release_notes_button, page.desktop_pet_button):
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert button.parentWidget().rect().contains(button.geometry())
    host.update_controller.check.assert_called_once_with(manual=True)
    host.update_controller.show_current_notes.assert_called_once_with()
    host.desktop_pet_manager.show_pet.assert_called_once_with()
    page.resize(1000, 900)
    app.processEvents()
    assert page._assistant_actions.direction() == QBoxLayout.Direction.LeftToRight
    host.close()


def test_tool_search_honors_permissions_and_only_navigates_unique_page():
    app = QApplication.instance() or QApplication([])
    host = QWidget()
    ctx = SimpleNamespace(env_config=SimpleNamespace(developer_mode=False))
    page = RemielleToolsInterface(ctx, host)
    page.open_route = Mock()
    page.on_interface_shown()
    host.show()
    app.processEvents()
    assert not page.pip_switch.isEnabled()
    page.search.setText('开发者')
    assert not page._empty.isHidden()
    QTest.keyClick(page.search, Qt.Key.Key_Return)
    page.open_route.assert_not_called()
    ctx.env_config.developer_mode = True
    page.on_interface_shown()
    assert not page.buttons['app_devtools_interface'].isHidden()
    page.search.setText('更新')
    QTest.keyClick(page.search, Qt.Key.Key_Return)
    page.open_route.assert_not_called()
    page.search.setText('配队')
    QTest.keyClick(page.search, Qt.Key.Key_Return)
    page.open_route.assert_called_once_with('predefined_team_interface')
    page.search.setText('刷本')
    assert not page.buttons['zzz_charge_plan_interface'].isHidden()
    page.search.clear()
    assert not any(button.isHidden() for button in page.buttons.values())
    host.pip_btn = SimpleNamespace(active=False, on_click=Mock())
    page.on_interface_shown()
    page.pip_switch.setChecked(True)
    assert not page.pip_switch.isChecked()
    host.pip_btn.on_click.assert_called_once()
    host.close()
