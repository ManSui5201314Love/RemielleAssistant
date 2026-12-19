"""原生记忆管理必须能改、删、关闭且保留草稿，不串到其他账号。"""
import os
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import Theme, setTheme

from zzz_od.gui.services.chat_controller import ChatController


@pytest.fixture
def host(tmp_path):
    app = QApplication.instance() or QApplication([])
    controller = ChatController(SimpleNamespace(current_instance_idx=1), SimpleNamespace(), root=tmp_path)
    store = controller.memory_store
    store.remember(1, kind='preference', topic='饮品', text='喜欢无糖茶',
        source={'conversation_id': 'a' * 32, 'message_index': 0, 'quote': '我喜欢无糖茶'},
        expected_revision=store.snapshot(1)['revision'])
    yield controller, app
    controller.shutdown()
    app.processEvents()


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_native_memory_editor_saves_correction_without_model_or_new_chat(host, theme):
    from zzz_od.gui.widgets.chat_memory_dialog import ChatMemoryDialog
    controller, app = host
    parent = QWidget()
    panel = ChatMemoryDialog(controller, parent)
    setTheme(theme)
    panel.open_memory()
    panel.resize(390, 680)
    app.processEvents()
    assert panel.entries.count() == 1
    assert panel.body.toPlainText() == '喜欢无糖茶'
    panel.body.setPlainText('现在更喜欢无糖乌龙茶')
    panel.save_button.click()
    assert controller.memory_snapshot()['entries'][0]['text'] == '现在更喜欢无糖乌龙茶'
    assert not controller.conversations
    assert '手动' in panel.source.text()
    panel.reject()
    parent.close()


def test_same_account_refresh_and_theme_change_do_not_erase_draft(host):
    from zzz_od.gui.widgets.chat_memory_dialog import ChatMemoryDialog
    controller, app = host
    parent = QWidget()
    panel = ChatMemoryDialog(controller, parent)
    panel.open_memory()
    panel.body.setPlainText('还没保存的草稿')
    controller.memory_changed.emit()
    setTheme(Theme.DARK)
    panel.apply_theme()
    assert panel.body.toPlainText() == '还没保存的草稿'
    panel.reject()
    panel.open_memory()
    assert panel.body.toPlainText() == '喜欢无糖茶'
    panel.reject()
    parent.close()


def test_account_switch_clears_old_text_and_rejects_old_identity(host):
    from zzz_od.gui.widgets.chat_memory_dialog import ChatMemoryDialog
    controller, app = host
    parent = QWidget()
    panel = ChatMemoryDialog(controller, parent)
    panel.open_memory()
    panel.body.setPlainText('账号一的私人草稿')
    controller.ctx.current_instance_idx = 2
    controller.account_changed()
    assert panel.entries.count() == 0
    assert panel.body.toPlainText() == ''
    assert controller.memory_snapshot()['entries'] == []
    panel.reject()
    parent.close()


def test_settings_entry_opens_shared_memory_manager(host):
    from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface
    controller, app = host
    page = RemielleChatInterface(controller)
    page.show()
    page.settings_panel.memory_button.click()
    assert page.memory_panel.isVisible()
    assert page.memory_panel.entries.count() == 1
    page.memory_panel.reject()
    page.close()


def test_dirty_memory_cannot_be_lost_by_toggling_feature(host):
    from zzz_od.gui.widgets.chat_memory_dialog import ChatMemoryDialog
    controller, app = host
    parent = QWidget()
    panel = ChatMemoryDialog(controller, parent)
    panel.open_memory()
    panel.body.setPlainText('尚未保存的偏好')
    assert not panel.enabled_switch.isEnabled()
    panel.discard_button.click()
    assert panel.enabled_switch.isEnabled()
    assert panel.body.toPlainText() == '喜欢无糖茶'
    panel.reject()
    parent.close()


def test_clearing_search_restores_memory_count_status(host):
    from zzz_od.gui.widgets.chat_memory_dialog import ChatMemoryDialog
    controller, app = host
    parent = QWidget()
    panel = ChatMemoryDialog(controller, parent)
    panel.open_memory()
    panel.search.setText('不存在的条目')
    assert panel.entries.count() == 0
    panel.search.clear()
    assert panel.entries.count() == 1
    assert '没有匹配' not in panel.status.text()
    panel.reject()
    parent.close()
