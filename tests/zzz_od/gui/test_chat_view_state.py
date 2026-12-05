"""隔离验证对话窗口销毁、弹窗草稿和窄窗历史，不访问真实凭据。"""
import os
import sys
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, qconfig, setTheme
from shiboken6 import isValid

from zzz_od.gui.services.chat_controller import ChatController
from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface
from zzz_od.gui.widgets.chat_history import ChatHistory
from zzz_od.gui.widgets.chat_message import ChatTranscript


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def view(app, tmp_path):
    controller = ChatController(SimpleNamespace(current_instance_idx=1), SimpleNamespace(), root=tmp_path)
    page = RemielleChatInterface(controller)
    page.resize(640, 660)
    page.show()
    app.processEvents()
    yield page, controller, app
    controller.shutdown()
    if isValid(page):
        page.close()
        page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_deleting_transcript_cancels_queued_scroll_callbacks(app):
    transcript = ChatTranscript()
    transcript.set_messages([{'role': 'assistant', 'content': '即将关闭的窗口'}])
    transcript.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(transcript)
    app.processEvents()


def test_deleted_page_is_disconnected_from_controller_and_theme(view, monkeypatch):
    page, controller, app = view
    errors = []
    monkeypatch.setattr(sys, 'excepthook', lambda kind, value, tb: errors.append(str(value)))
    app.processEvents()
    page.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(page)
    for action in (app.processEvents, lambda: controller.approval_requested.emit(None),
                   lambda: controller.question_requested.emit(None), controller.changed.emit,
                   lambda: controller.delta.emit('迟到正文'), lambda: controller.activity.emit('迟到状态'),
                   lambda: controller.error.emit('迟到错误'), lambda: controller.busy_changed.emit(False),
                   qconfig.themeChangedFinished.emit):
        try:
            action()
        except RuntimeError as error:
            errors.append(str(error))
    assert errors == []


def test_refresh_preserves_unsaved_dialog_option_and_cancel_does_not_save(view):
    page, controller, _ = view
    page.settings_button.click()
    page.auto_approve_switch.setChecked(True)
    controller.reload()
    assert page.auto_approve_switch.isChecked()
    assert controller.settings['auto_approve'] is False
    page.settings_panel.reject()
    page.settings_button.click()
    assert page.auto_approve_switch.isChecked() is False


def test_other_view_saved_option_is_synchronized_and_account_switch_closes_editing(view):
    page, controller, _ = view
    page.settings_button.click()
    assert controller.save_settings('v4', 'high', auto_approve=True)
    assert page.auto_approve_switch.isChecked()
    page.auto_approve_switch.setChecked(False)
    controller.ctx.current_instance_idx = 2
    controller.account_changed()
    assert page.settings_panel.isHidden()
    assert controller.settings['auto_approve'] is True


def test_api_error_remains_visible_through_unrelated_refresh(view, monkeypatch):
    page, controller, _ = view
    assert controller.save_key('offline-dialog-test-key')
    page.api_button.click()
    def denied():
        raise OSError('simulated local permission denial')
    monkeypatch.setattr(controller.secrets, 'delete', denied)
    assert controller.delete_key() is False
    error_text = page.key_status.text()
    assert '失败' in error_text
    controller.reload()
    assert page.key_status.text() == error_text
    page.api_panel.reject()
    page.api_button.click()
    assert page.key_status.text() == '密钥已保存在本机'


def test_history_refresh_reuses_items_and_preserves_scroll_focus_and_selection(app):
    history = ChatHistory()
    history.resize(250, 480)
    values = [{'id': str(index), 'title': f'对话 {index}'} for index in range(100)]
    history.set_conversations(values, '0')
    history.show()
    app.processEvents()
    history.search.setFocus()
    bar = history.list.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    app.processEvents()
    first = history.list.itemAt(QPoint(20, 16))
    first_id = first.data(Qt.ItemDataRole.UserRole)
    offset = history.list.visualItemRect(first).top()
    selected = history.list.currentItem()
    history.set_conversations([{'id': 'new', 'title': '新增会话'}, *values], '0')
    app.processEvents()
    visible = history.list.itemAt(QPoint(20, 16))
    assert visible.data(Qt.ItemDataRole.UserRole) == first_id
    assert abs(history.list.visualItemRect(visible).top() - offset) <= 2
    assert history.list.currentItem() is selected
    assert history.search.hasFocus()
    history.close()
    history.deleteLater()


def test_narrow_history_uses_full_page_returns_and_switches_to_wide_layout(view):
    page, controller, app = view
    controller.new_conversation()
    for theme in (Theme.LIGHT, Theme.DARK):
        setTheme(theme)
        page.history_button.click()
        app.processEvents()
        assert page.history_panel.isVisible() and page.main.isHidden()
        assert page.minimumSizeHint().width() <= page.width()
        assert page.history_panel.width() > 500
        assert page.history_panel.back_button.isVisible()
        page.history_panel.back_button.click()
        assert page.main.isVisible() and page.history_panel.isHidden()
        page.history_button.click()
        page.history_panel.list.itemClicked.emit(page.history_panel.list.item(0))
        assert page.main.isVisible() and page.history_panel.isHidden()
        page.history_button.click()
        page.history_panel.new_button.click()
        assert page.main.isVisible() and page.history_panel.isHidden()
    page.history_button.click()
    page.resize(1100, 760)
    app.processEvents()
    assert page.history_panel.isVisible() and page.main.isVisible()
    assert not page.history_panel.back_button.isVisible()
    assert page.history_panel.width() == 190


def test_generating_in_narrow_history_still_allows_return(view):
    page, controller, app = view
    with patch.object(ChatController, 'busy', new_callable=PropertyMock, return_value=True):
        controller.busy_changed.emit(True)
        page.history_button.click()
        app.processEvents()
        assert page.history_panel.back_button.isEnabled()
        assert not page.history_panel.list.isEnabled()
        assert not page.history_panel.new_button.isEnabled()
        page.history_panel.back_button.click()
        assert page.main.isVisible() and page.stop_button.isVisible()


@pytest.mark.parametrize('wide_open', [True, False])
def test_narrow_history_return_preserves_wide_sidebar_preference(view, wide_open):
    page, controller, app = view
    page.resize(1100, 760)
    app.processEvents()
    if not wide_open:
        page.history_button.click()
    assert page.history_panel.isVisible() == wide_open
    page.resize(640, 660)
    app.processEvents()
    assert page.main.isVisible() and page.history_panel.isHidden()
    page.history_button.click()
    page.history_panel.back_button.click()
    page.resize(1100, 760)
    app.processEvents()
    assert page.history_panel.isVisible() == wide_open
    assert page.main.isVisible()


def test_narrow_history_keyboard_activation_opens_selected_conversation(view):
    page, controller, app = view
    controller.new_conversation()
    first = controller.current_conversation_id
    controller.new_conversation()
    page.history_button.click()
    item = next(page.history_panel.list.item(row) for row in range(page.history_panel.list.count())
                if page.history_panel.list.item(row).data(Qt.ItemDataRole.UserRole) == first)
    page.history_panel.list.setCurrentItem(item)
    assert controller.current_conversation_id != first
    page.history_panel.list.setFocus()
    QTest.keyClick(page.history_panel.list, Qt.Key.Key_Return)
    app.processEvents()
    assert controller.current_conversation_id == first
    assert page.main.isVisible() and page.history_panel.isHidden()


@pytest.mark.parametrize('kind', ['question', 'approval'])
def test_new_interaction_returns_from_narrow_history_to_visible_controls(view, kind):
    import time

    from zzz_od.ai.game_tools import ToolRequest
    from zzz_od.ai.interaction_tools import Question
    from zzz_od.gui.services.chat_controller import Invocation, Turn
    page, controller, app = view
    controller.new_conversation()
    page.history_button.click()
    turn = Turn('offline-turn', 1, controller.current_conversation_id, 0)
    invocation = Invocation(turn, 'ask_user_question' if kind == 'question' else 'start_task', {})
    request = (Question.parse({'question': '什么时候运行？', 'allow_custom': True,
                              'options': [{'id': 'a', 'label': '早晨'}, {'id': 'b', 'label': '晚上'}]})
               if kind == 'question' else ToolRequest('start_task', {}, 1, '启动任务', '离线状态验证，不会执行'))
    controller._turn = turn
    controller._pending = ('offline-request', invocation, request, time.monotonic() + 300)
    if kind == 'question':
        controller.question_requested.emit(controller.pending_question)
    else:
        controller.approval_requested.emit(controller.pending_approval)
    app.processEvents()
    assert page.main.isVisible() and page.history_panel.isHidden()
    assert (page.question_card if kind == 'question' else page.approval_card).isVisible()


def test_history_search_empty_state_rename_and_removal_keep_identity(app):
    history = ChatHistory()
    values = [{'id': 'a', 'title': '日常记录'}, {'id': 'b', 'title': '其他记录'}]
    history.set_conversations(values, 'a')
    first = history.list.item(0)
    values[0]['title'] = '日常安排'
    history.set_conversations(values, 'a')
    assert history.list.item(0) is first and first.text() == '日常安排'
    history.search.setText('没有匹配')
    assert history.list.count() == 0 and history.empty.text() == '没有匹配的对话'
    history.search.setText('日常')
    assert history.list.count() == 1 and history.list.item(0).text() == '日常安排'
    history.set_conversations(values[1:], 'b')
    assert history.list.count() == 0
    history.search.clear()
    assert history.list.count() == 1 and history.list.currentItem().data(Qt.ItemDataRole.UserRole) == 'b'
    history.deleteLater()
