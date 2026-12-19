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
def test_records_switch_categories_and_show_partial_pool_without_html(controller_context, theme):
    from zzz_od.gui.widgets.miyoushe_dashboard import MiyousheRecordsView

    app, controller, _ = controller_context
    setTheme(theme)
    controller.dashboard = {'sections': {
        'agents': {'ok': True, 'data': [{'name': '<b>安比</b>', 'level': 60, 'rarity': 'A', 'rank': 2,
                                      'element': 203, 'specialty': 2}]},
        'bangboos': {'ok': True, 'data': [{'name': '鲨牙布', 'level': 60, 'rarity': 'S', 'rank': 3}]},
        'gacha': {'ok': True, 'data': {'pools': {
            'GACHA_TYPE_PERMANENT': {'ok': True, 'data': {'complete': False, 'records': [{
                'time': '2026-12-05T10:00:00+08:00', 'name': '莱卡恩', 'rarity': 'S', 'item_type': '代理人'}]}},
            'GACHA_TYPE_CHARACTER_UP': {'ok': False, 'error': '需要安全验证'}}}}}}
    view = MiyousheRecordsView(controller)
    try:
        assert view.table.item(0, 0).text() == '<b>安比</b>'
        assert view.table.item(0, 4).text() == '电 / 击破'
        view.category.setCurrentIndex(1)
        assert view.table.item(0, 0).text() == '鲨牙布'
        view.category.setCurrentIndex(2)
        assert view.table.item(0, 1).text() == '莱卡恩'
        assert '分页' in view.status.text()
        view.pool.setCurrentIndex(1)
        assert view.table.rowCount() == 0 and '安全验证' in view.status.text()
        controller.account_changed(2)
        view.category.setCurrentIndex(0)
        assert view.table.rowCount() == 0
    finally:
        view.close()


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_qr_is_decodable_and_expired_code_is_removed(panel, theme):
    app, controller, _, widget = panel
    setTheme(theme)
    app.processEvents()
    assert widget.qr_box.isHidden() and widget.records.isHidden()
    assert widget.instruction.isVisible() and widget.login_button.isEnabled()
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
    assert '过期' in widget.status_label.text() and widget.qr_box.isHidden()
    assert not widget.cancel_button.isVisible()


def test_records_use_current_game_names_for_new_element_and_specialty(controller_context):
    from zzz_od.gui.widgets.miyoushe_dashboard import MiyousheRecordsView

    _, controller, _ = controller_context
    controller.dashboard = {'sections': {'agents': {'ok': True, 'data': [{
        'name': '演示代理人', 'level': 60, 'rarity': 'S', 'rank': 0,
        'element': 300, 'specialty': 7}]}}}
    view = MiyousheRecordsView(controller)
    try:
        assert view.table.item(0, 4).text() == '流明 / 锋御'
    finally:
        view.close()


def test_gacha_portraits_keep_s_rank_results_and_expand_all_draws(controller_context):
    from zzz_od.gui.widgets.miyoushe_dashboard import MiyousheRecordsView

    _, controller, _ = controller_context
    controller.dashboard = {'sections': {'gacha': {'ok': True, 'data': {'pools': {
        'GACHA_TYPE_PERMANENT': {'ok': True, 'data': {'complete': False, 'records': [
            {'id': str(4 - i), 'item_id': 9999, 'name': '演示记录', 'rarity': rank,
             'time': '2026-12-05T10:00:00+08:00', 'item_type': '音擎'}
            for i, rank in enumerate(['S', 'B', 'S', 'A'])]}}
    }}}}}
    view = MiyousheRecordsView(controller)
    view.resize(620, 700)
    view.show()
    try:
        view.category.setCurrentIndex(2)
        assert len(view.gallery.tiles) == 2
        assert view.table.rowCount() == 4 and view.table.isHidden()
        assert 'S 级 2 条' in view.status.text()
        view.details_button.click()
        assert not view.table.isHidden()
        assert '收起' in view.details_button.text()
        controller.account_changed(2)
        assert not view.gallery.tiles and view.table.rowCount() == 0
    finally:
        view.close()


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_home_gacha_failed_channels_are_unknown_and_partial_scope_is_explicit(controller_context, theme):
    from zzz_od.gui.widgets.miyoushe_dashboard import MiyousheOverviewCard
    from zzz_od.miyoushe.record_models import GACHA_POOLS

    _, controller, _ = controller_context
    setTheme(theme)
    pools = {key: {'ok': False, 'error': '请在米游社 App 完成安全验证'} for key in GACHA_POOLS}
    controller.dashboard = {'sections': {
        'profile': {'ok': True, 'data': {'active_days': 10}},
        'gacha': {'ok': False, 'error': '调频频道均未能读取', 'data': {'pools': pools}}}}
    widget = MiyousheOverviewCard()
    try:
        widget.set_controller(controller)
        assert '未知' in widget.gacha.text()
        assert '暂无 S 级' not in widget.gacha.text()
        assert '安全验证' in widget.gacha.toolTip()
        assert not widget.gacha_gallery.tiles
        pools['GACHA_TYPE_PERMANENT'] = {'ok': True, 'data': {'records': [], 'complete': True}}
        controller.dashboard['sections']['gacha']['ok'] = True
        controller.changed.emit()
        assert '已同步 0 条' in widget.gacha.text()
        assert '1/6 个频道' in widget.gacha.text()
        assert '可见记录中暂无 S 级' in widget.gacha.text()
        assert '安全验证' in widget.gacha.toolTip()
    finally:
        widget.close()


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
    assert widget.note_values['weekly_task'].text() == '未知'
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
    assert widget.note_values['energy'].text() == '未知'


def test_connected_panel_puts_sync_before_records_and_hides_login_instruction(panel):
    app, controller, service, widget = panel
    service.bind(1, Credentials('123456', 'a' * 32, {'ltoken': 'private', 'ltuid': '123456'}),
                 [Role('100000001', 'prod_gf_cn', '测试角色', '官服', 60)])
    controller.reload()
    controller.notes = {'energy': {'current': 180, 'maximum': 240},
                        'observed_at': '2026-12-05T11:00:00.123456+08:00'}
    controller.changed.emit()
    app.processEvents()
    assert widget.instruction.isHidden() and widget.records.isVisible()
    assert widget.qr_box.isHidden()
    assert widget.refresh_button.y() < widget.notes_cards.y()
    assert widget.notes_source.text() == '米游社接口快照 · 2026-12-05 11:00:00'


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
    assert dialog.panel.account_label.text() == '未知'
    assert '02' in dialog.panel.account_label.toolTip()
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
