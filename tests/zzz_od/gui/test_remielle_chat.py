"""离线验证对话页交互、安全文本显示及深浅色布局。"""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme

from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface


class DummyController(QObject):
    changed = Signal()
    delta = Signal(str)
    activity = Signal(str)
    approval_requested = Signal(object)
    busy_changed = Signal(bool)
    error = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.busy = False
        self.messages = []
        self.conversations = [{'id': 'one', 'title': '对话一'}]
        self.current_conversation_id = 'one'
        self.settings = {'model': 'v4', 'intensity': 'high', 'has_key': False}
        self.status_text = ''
        self.pending_approval = None
        self.streaming_text = ''
        for name in ('send', 'cancel', 'new_conversation', 'select_conversation',
                     'delete_conversation', 'save_settings', 'delete_key', 'approve', 'reload'):
            setattr(self, name, Mock(return_value=True))


@pytest.fixture
def page():
    """创建不连接任何外部服务的对话页。"""
    app = QApplication.instance() or QApplication([])
    controller = DummyController()
    widget = RemielleChatInterface(controller)
    widget.resize(800, 850)
    widget.show()
    app.processEvents()
    yield widget, controller, app
    widget.close()


def test_settings_and_send_cancel(page) -> None:
    widget, controller, _ = page
    assert widget.model_combo.count() == 2
    for index, value in enumerate(('none', 'low', 'high', 'max')):
        widget.intensity_combo.setCurrentIndex(index)
        widget.model_combo.setCurrentIndex(1)
        widget.key_input.setText('offline-test-key')
        widget.save_button.click()
        controller.save_settings.assert_called_with('v4-pro', value, 'offline-test-key')
        assert not widget.key_input.text()
    widget.input.setPlainText('查看任务')
    widget.send_button.click()
    controller.send.assert_called_once_with('查看任务')
    assert not widget.input.toPlainText()
    controller.busy = True
    controller.busy_changed.emit(True)
    assert not widget.send_button.isEnabled()
    assert not widget.conversation_combo.isEnabled()
    assert not widget.settings_panel.isEnabled()
    widget.stop_button.click()
    controller.cancel.assert_called_once()


def test_stream_plain_text_and_snapshot(page) -> None:
    widget, controller, _ = page
    payload = '<a href="file:///secret">hello</a><script>bad()</script>'
    controller.delta.emit(payload)
    assert payload in widget.transcript.toPlainText()
    controller.messages = [{'role': 'assistant', 'content': '完整回答', 'state': 'complete'}]
    controller.changed.emit()
    assert '完整回答' in widget.transcript.toPlainText()
    assert payload not in widget.transcript.toPlainText()


def test_empty_state_suggestions_only_fill_input_and_restore_stream(page) -> None:
    widget, controller, _ = page
    assert widget.history_stack.currentWidget() is widget.welcome
    widget.prompt_buttons[0].click()
    assert widget.input.toPlainText() == '帮我看看今天的任务记录'
    controller.send.assert_not_called()
    controller.messages = [{'role': 'user', 'content': '你好', 'state': 'complete'}]
    controller.streaming_text = '正在生成的正文'
    controller.changed.emit()
    assert widget.history_stack.currentWidget() is widget.transcript
    assert widget.transcript.toPlainText().count('正在生成的正文') == 1


def test_pet_chat_uses_same_controller_and_close_keeps_generation(page) -> None:
    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    widget, controller, app = page
    pet_chat = PetChatWindow(controller)
    pet_chat.show_near()
    app.processEvents()
    assert pet_chat.isVisible() and pet_chat.page.controller is controller
    assert not pet_chat.testAttribute(Qt.WidgetAttribute.WA_QuitOnClose)
    pet_chat.page.input.setPlainText('从桌宠发出的消息')
    pet_chat.page.send_button.click()
    controller.send.assert_called_once_with('从桌宠发出的消息')
    controller.streaming_text = '两个窗口共享正文'
    controller.changed.emit()
    assert '两个窗口共享正文' in widget.transcript.toPlainText()
    assert '两个窗口共享正文' in pet_chat.page.transcript.toPlainText()
    controller.pending_approval = {'id': 'same', 'title': '启动任务', 'details': '同一账号'}
    controller.approval_requested.emit(controller.pending_approval)
    assert not widget.approval_card.isHidden() and not pet_chat.page.approval_card.isHidden()
    pet_chat.close()
    assert not pet_chat.isVisible()
    controller.cancel.assert_not_called()
    pet_chat.show_near()
    assert pet_chat.isVisible()
    pet_chat.close()
    pet_chat.deleteLater()


def test_approval_and_theme_snapshots(page, tmp_path) -> None:
    widget, controller, app = page
    for accepted in (True, False):
        controller.pending_approval = {'id': 'request', 'title': '启动任务', 'details': '账号甲：咖啡店任务'}
        controller.approval_requested.emit(controller.pending_approval)
        assert not widget.approval_card.isHidden()
        assert widget.approval_details.toPlainText() == '账号甲：咖啡店任务'
        (widget.approve_button if accepted else widget.reject_button).click()
        controller.approve.assert_called_with('request', accepted)
    for theme in (Theme.LIGHT, Theme.DARK):
        setTheme(theme)
        app.processEvents()
        assert widget.grab().save(str(tmp_path / f'{theme.value}.png'))
    controller.pending_approval = None
    controller.changed.emit()
    assert widget.approval_card.isHidden()

def test_destructive_actions_require_confirmation(page, monkeypatch) -> None:
    widget, controller, _ = page
    dialog = Mock()
    dialog.exec.return_value = False
    monkeypatch.setattr('zzz_od.gui.view.ai.remielle_chat_interface.MessageBox', Mock(return_value=dialog))
    widget.delete_button.click()
    widget._delete_key()
    controller.delete_conversation.assert_not_called()
    controller.delete_key.assert_not_called()
    dialog.exec.return_value = True
    widget.delete_button.click()
    widget._delete_key()
    controller.delete_conversation.assert_called_once()
    controller.delete_key.assert_called_once()


def test_expanded_layout_sizes(page, tmp_path) -> None:
    """设置和确认卡同时展开时，常用窗口下输入与按钮保持可见。"""
    widget, controller, app = page
    widget.settings_panel.show()
    controller.messages = [{'role': 'assistant', 'content': '好好市民，先看看今天的任务吧。', 'state': 'complete'}]
    controller.pending_approval = {'id': 'r', 'title': '确认启动任务', 'details': '当前账号：测试账号\n任务：咖啡店；确认后将提交执行。'}
    controller.changed.emit()
    for width in (800, 1040):
        for theme in (Theme.LIGHT, Theme.DARK):
            widget.resize(width, 840)
            setTheme(theme)
            app.processEvents()
            assert widget.input.geometry().bottom() < widget.height()
            assert widget.send_button.mapTo(widget, widget.send_button.rect().bottomRight()).y() < widget.height()
            assert widget.transcript.height() >= 110
            assert widget.grab().save(str(tmp_path / f'chat-{width}-{theme.value}.png'))
