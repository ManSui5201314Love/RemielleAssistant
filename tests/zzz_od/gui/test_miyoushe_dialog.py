"""扫码入口的二维码、账号切换、选角与错误恢复交互。"""
import os
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import cv2
import numpy as np
import pytest
from PySide6.QtGui import QFont, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setFontFamilies, setTheme

from zzz_od.gui.services.miyoushe_controller import MiyousheController
from zzz_od.gui.widgets.miyoushe_dialog import MiyousheDialog, MiyoushePanel
from zzz_od.gui.widgets.remielle_theme import skin_palette
from zzz_od.miyoushe.models import Credentials, Role
from zzz_od.miyoushe.service import MiyousheService
from zzz_od.miyoushe.store import MiyousheStore


@pytest.fixture
def controller_context(tmp_path):
    app = QApplication.instance() or QApplication([])
    service = MiyousheService(MiyousheStore(tmp_path), Mock())
    controller = MiyousheController(service, 1)
    yield app, controller, service
    controller.shutdown()
    app.processEvents()


@pytest.fixture
def panel(controller_context):
    app, controller, service = controller_context
    widget = MiyoushePanel(controller)
    widget.resize(540, 740)
    widget.show()
    app.processEvents()
    yield app, controller, service, widget
    widget.close()
    app.processEvents()


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_qr_is_decodable_and_expired_code_is_removed(panel, theme):
    app, controller, _, widget = panel
    setTheme(theme)
    app.processEvents()
    color = widget.grab().toImage().pixelColor(12, widget.height() // 2)
    assert color.name() == skin_palette().panel_top
    url = 'https://user.miyoushe.com/qr?ticket=demonstration-only'
    controller.qr_url, controller.state = url, 'pending'
    controller.status_text = '请用米游社 App 扫码'
    controller._job = 'demonstration'
    controller.changed.emit()
    app.processEvents()
    image = widget.qr_label.pixmap().toImage().convertToFormat(QImage.Format.Format_Grayscale8)
    pixels = np.frombuffer(image.bits(), dtype=np.uint8).reshape(image.height(), image.bytesPerLine())[:, :image.width()]
    assert cv2.QRCodeDetector().detectAndDecode(pixels)[0] == url
    assert not widget.login_button.isEnabled()
    assert widget.cancel_button.isVisible()
    controller._job, controller.qr_url, controller.state = '', '', 'qr_expired'
    controller.status_text = '二维码已过期，请重新获取'
    controller.changed.emit()
    assert widget.qr_label.pixmap().isNull()
    assert widget.login_button.isEnabled()
    assert '过期' in widget.status_label.text()
    assert not widget.cancel_button.isVisible()


def test_role_selection_notes_error_and_logout(panel):
    _, controller, service, widget = panel
    auth = Credentials('123456', 'a' * 32, {'ltoken': 'private', 'ltuid': '123456'})
    roles = [Role('100000001', 'prod_gf_cn', '<b>共犯</b>', '官服', 60),
             Role('200000001', 'prod_qd_cn', '共犯二', '渠道服', 50)]
    service.bind(1, auth, roles)
    controller.reload()
    assert widget.role_combo.currentData() == ''
    assert not widget.refresh_button.isEnabled()
    widget.role_combo.setCurrentIndex(widget.role_combo.findData('200000001'))
    assert service.snapshot(1)['selected_role']['uid'] == '200000001'
    assert widget.refresh_button.isEnabled()
    controller.notes = {'energy': {'current': 180, 'maximum': 240},
                        'engagement': {'current': 200, 'maximum': 400},
                        'observed_at': '2026-12-04T20:00:00+08:00'}
    controller.changed.emit()
    assert '180 / 240' in widget.notes_label.text()
    assert '200 / 400' in widget.notes_label.text()
    assert widget.note_values['energy'].text() == '180 / 240'
    assert widget.note_bars['energy'].value() == 75
    assert not widget.notes_cards.isHidden()
    assert widget.note_values['weekly_task'].text() == '暂无数据'
    assert widget.note_bars['weekly_task'].isHidden()
    controller.notes['energy'] = {'current': 300, 'maximum': 240}
    controller.changed.emit()
    assert widget.note_bars['energy'].value() == 100
    controller.notes['energy'] = {'current': 0, 'maximum': 0}
    controller.changed.emit()
    assert widget.note_bars['energy'].isHidden()
    controller.state, controller.status_text = 'verification', '请在米游社 App 完成安全验证'
    controller.changed.emit()
    assert '安全验证' in widget.status_label.text()
    widget.logout_button.click()
    assert service.snapshot(1)['state'] == 'not_logged_in'
    assert widget.role_combo.isHidden()
    assert '180' not in widget.notes_label.text()
    assert widget.notes_cards.isHidden()
    assert widget.note_values['energy'].text() == '暂无数据'


def test_close_cancels_active_scan_and_account_change_clears_qr(panel):
    app, controller, _, _ = panel
    dialog = MiyousheDialog(controller)
    dialog.show()
    controller._job = 'demonstration'
    controller.state, controller.qr_url = 'pending', 'https://user.miyoushe.com/qr?ticket=demo'
    controller.changed.emit()
    dialog.close()
    assert controller._cancel.is_set()
    assert not controller.qr_url
    controller._job = ''
    controller.account_changed(2)
    app.processEvents()
    assert '02' in dialog.panel.account_label.text()
    assert dialog.panel.qr_label.pixmap().isNull()


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_dialog_scroll_view_keeps_theme_background_and_narrow_controls_reachable(controller_context, theme):
    app, controller, _ = controller_context
    old_font = app.font()
    setFontFamilies(['Microsoft YaHei', 'Microsoft YaHei UI', 'Segoe UI'])
    app.setFont(QFont('Microsoft YaHei', 10))
    setTheme(theme)
    dialog = MiyousheDialog(controller)
    dialog.show()
    QTest.qWait(120)
    image = dialog.grab().toImage()
    assert image.pixelColor(12, image.height() // 2).name() == skin_palette().panel_top
    dialog.resize(420, 480)
    app.processEvents()
    from PySide6.QtWidgets import QScrollArea
    scroll = dialog.findChild(QScrollArea)
    assert scroll.horizontalScrollBar().maximum() == 0
    scroll.ensureWidgetVisible(dialog.panel.login_button)
    app.processEvents()
    assert dialog.panel.login_button.isVisibleTo(scroll)
    dialog.close()
    app.setFont(old_font)
