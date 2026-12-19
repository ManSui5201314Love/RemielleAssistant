"""离线验证对话页交互、安全文本显示及深浅色布局。"""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QLabel
from qfluentwidgets import Theme, fontFamilies, setFontFamilies, setTheme

from zzz_od.gui.view.ai.remielle_chat_interface import RemielleChatInterface


class DummyController(QObject):
    changed = Signal()
    receipt_changed = Signal(object)
    delta = Signal(str)
    activity = Signal(str)
    approval_requested = Signal(object)
    question_requested = Signal(object)
    sources_changed = Signal()
    tool_steps_changed = Signal()
    diagrams_changed = Signal()
    stream_reset = Signal()
    busy_changed = Signal(bool)
    error = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.busy = False
        self.messages = []
        self.conversations = [{'id': 'one', 'title': '对话一'}]
        self.current_conversation_id = 'one'
        self.settings = {'model': 'v4', 'intensity': 'high', 'has_key': False, 'web_search': True, 'auto_approve': False}
        self.status_text = ''
        self.pending_approval = None
        self.pending_question = None
        self.sources = []
        self.streaming_text = ''
        self.tool_steps = []
        self.diagrams = []
        self.account_id = 1
        for name in ('send', 'cancel', 'new_conversation', 'select_conversation',
                     'delete_conversation', 'request_task_action', 'save_settings', 'save_key', 'delete_key', 'approve', 'reload', 'answer_question', 'skip_question'):
            setattr(self, name, Mock(return_value=True))
        self.save_settings.side_effect = self._save_settings

    def _save_settings(self, model, intensity, key=None, **options):
        self.settings.update(model=model, intensity=intensity, **options)
        self.changed.emit()
        return True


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


def task_message(state='partial', request_id='a' * 32):
    from zzz_od.ai.task_receipt import make_receipt, receipt_text
    rows = [{'name': '咖啡店', 'state': 'succeeded', 'status': '已购买咖啡'},
            {'name': '体力计划', 'state': 'skipped', 'status': '请先添加体力计划'},
            {'name': '录像店', 'state': 'running' if state == 'running' else 'succeeded', 'status': ''}]
    receipt = make_receipt(request_id, '每日任务', True, {'state': state, 'tasks': rows})
    return {'role': 'system', 'state': 'complete', 'content': receipt_text(receipt), 'task_receipt': receipt}


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_inline_task_receipt_updates_in_both_views_without_model_or_rebuilding(page, theme):
    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    widget, controller, app = page
    setTheme(theme)
    controller.messages = [task_message('running'), {'role': 'assistant', 'content': '正在处理。'}]
    controller.changed.emit()
    pet = PetChatWindow(controller)
    pet.resize(640, 660)
    pet.show()
    app.processEvents()
    try:
        main = widget.transcript.items[0].receipt
        small = pet.page.transcript.items[0].receipt
        body = widget.transcript.items[1].body
        main.toggle.click()
        assert main.details.isVisible() and not small.details.isVisible()
        controller.messages[0] = task_message()
        controller.receipt_changed.emit(controller.messages[0])
        app.processEvents()
        assert widget.transcript.items[1].body is body
        assert widget.transcript.items[0].receipt is main and pet.page.transcript.items[0].receipt is small
        for view in (main, small):
            assert '部分完成' in view.status.text()
            assert '跳过' in view.summary.text()
            assert view.toggle.geometry().right() < view.width()
            assert view.status.geometry().right() < view.width()
        assert main.toggle.isChecked() and not small.toggle.isChecked()
        main.attention.click()
        app.processEvents()
        assert [row.title.text() for row in main.rows if not row.isHidden()] == ['体力计划']
        assert '请先添加体力计划' in main.rows[1].reason.text()
        main.copy_button.click()
        assert '已购买咖啡' in app.clipboard().text() and '请先添加体力计划' in app.clipboard().text()
        controller.send.assert_not_called()
        controller.approve.assert_not_called()
        controller.messages[0] = task_message(request_id='b' * 32)
        controller.changed.emit()
        assert not main.toggle.isChecked() and not main.attention.isChecked()
    finally:
        pet.close()
        setTheme(Theme.LIGHT)


def test_locate_latest_task_outside_recent_page_without_sending_or_losing_draft(page):
    widget, controller, app = page
    controller.current_conversation_id = 'long-history'
    older = task_message(request_id='b' * 32)
    current = task_message()
    forged = dict(older, role='assistant')
    controller.messages = [older, current] + [{'role': 'user', 'content': f'第{i}条'} for i in range(300)] + [forged]
    controller.changed.emit()
    widget.input.setPlainText('还没写完')
    app.processEvents()
    assert widget.receipt_button.isVisible() and len(widget.transcript.items) == 40
    widget.receipt_button.click()
    app.processEvents()
    widget.receipt_button.click()
    app.processEvents()
    target = next(item for item in widget.transcript.items if item.receipt is not None)
    assert target.receipt.data['request_id'] == 'a' * 32 and target.receipt.details.isVisible()
    assert abs(widget.transcript.verticalScrollBar().value() - target.y()) <= 2
    assert len(widget.transcript.items) == 40 and widget.transcript.newer_button.isVisible()
    widget.transcript.newer_button.click()
    app.processEvents()
    assert len(widget.transcript.items) == 80
    widget.transcript.jump_button.click()
    app.processEvents()
    assert '第299条' in widget.transcript.toPlainText() and len(widget.transcript.items) == 40
    assert widget.transcript.newer_button.isHidden()
    assert widget.input.toPlainText() == '还没写完'
    controller.send.assert_not_called()
    controller.current_conversation_id = 'other'
    controller.messages = [forged]
    controller.changed.emit()
    assert widget.receipt_button.isHidden()


def test_draft_grows_with_lines_and_pending_action_preserves_cancel_and_draft(page):
    widget, controller, app = page
    widget.resize(640, 660)
    app.processEvents()
    initial = widget.input.height()
    text = '待确认的计划\n' * 18
    widget.input.setPlainText(text)
    app.processEvents()
    assert initial < widget.input.height() < widget.height() / 4
    assert widget.input.verticalScrollBar().maximum() > 0
    controller.busy = True
    controller.pending_approval = {'id': 'pending', 'title': '运行日常', 'details': '<b>账号</b>：测试角色',
                                   'confirm_text': '跳过缺项并运行'}
    controller.changed.emit()
    app.processEvents()
    assert widget.approval_details.toPlainText() == '<b>账号</b>：测试角色'
    assert widget.approval_details.height() < 56
    assert widget.approve_button.text() == '跳过缺项并运行'
    assert widget.model_combo.isHidden() and widget.stop_button.isVisible()
    widget.stop_button.click()
    controller.cancel.assert_called_once()
    controller.busy = False
    controller.pending_approval = None
    controller.changed.emit()
    assert widget.input.toPlainText() == text and widget.model_combo.isVisible()
    widget.input.clear()
    app.processEvents()
    assert widget.input.height() == initial


def test_receipt_focus_excludes_finished_cycles_and_can_reveal_disabled(page):
    widget, controller, app = page
    message = task_message()
    receipt = message['task_receipt']
    receipt['tasks'] += [
        {'name': '已刮', 'state': 'skipped', 'status': '本周期已完成'},
        {'name': '未开启的任务', 'state': 'disabled', 'status': '任务未启用'}]
    receipt['total'] = 5
    controller.messages = [message]
    controller.changed.emit()
    app.processEvents()
    view = widget.transcript.items[0].receipt
    view.toggle.click()
    assert view.rows[-1].isHidden()
    view.disabled_toggle.click()
    assert not view.rows[-1].isHidden()
    view.attention.click()
    assert [row.title.text() for row in view.rows if not row.isHidden()] == ['体力计划']
    assert not view.disabled_toggle.isVisible()
    view.attention.click()
    assert not view.rows[-1].isHidden()
    controller.send.assert_not_called()


def test_expanding_and_updating_receipt_preserves_reading_position_and_draft(page):
    widget, controller, app = page
    controller.messages = [task_message('running')] + [
        {'role': 'assistant', 'content': f'此前的对话 {index}' * 7} for index in range(9)]
    controller.changed.emit()
    for _ in range(4):
        app.processEvents()
    scroll = widget.transcript.verticalScrollBar()
    assert scroll.maximum() > 100
    scroll.setValue(30)
    widget.input.setPlainText('尚未发送的草稿')
    widget.transcript.items[0].receipt.toggle.click()
    for _ in range(4):
        app.processEvents()
    assert scroll.value() == 30
    controller.messages[0] = task_message()
    controller.receipt_changed.emit(controller.messages[0])
    for _ in range(4):
        app.processEvents()
    assert scroll.value() == 30
    assert widget.input.toPlainText() == '尚未发送的草稿'


def test_invalid_or_model_owned_receipt_is_plain_text(page):
    widget, controller, app = page
    invalid = task_message()
    invalid['task_receipt']['action'] = 'start_task'
    controller.messages = [invalid, {**task_message(), 'role': 'assistant'}]
    controller.changed.emit()
    app.processEvents()
    assert all(item.receipt is None and item.body.isVisible() for item in widget.transcript.items)
    controller.send.assert_not_called()


def test_settings_and_send_cancel(page) -> None:
    widget, controller, _ = page
    assert widget.model_combo.count() == 2
    assert widget.composer.isAncestorOf(widget.model_combo)
    assert widget.composer.isAncestorOf(widget.intensity_combo)
    assert widget.composer.isAncestorOf(widget.web_search_switch)
    for index, value in enumerate(('none', 'low', 'high', 'max')):
        widget.intensity_combo.setCurrentIndex(index)
        widget.model_combo.setCurrentIndex(1)
        controller.save_settings.assert_called_with('v4-pro', value, web_search=True)
    widget.key_input.setText('offline-test-key')
    widget.save_key_button.click()
    controller.save_key.assert_called_once_with('offline-test-key')
    assert not widget.key_input.text()
    widget.input.setPlainText('查看任务')
    widget.send_button.click()
    controller.send.assert_called_once_with('查看任务')
    assert not widget.input.toPlainText()
    controller.busy = True
    controller.busy_changed.emit(True)
    assert not widget.send_button.isEnabled()
    assert not widget.history_panel.list.isEnabled()
    assert not widget.history_panel.new_button.isEnabled()
    assert not widget.settings_panel.isEnabled()
    assert not widget.api_panel.isEnabled()
    assert not widget.model_combo.isEnabled()
    assert not widget.intensity_combo.isEnabled()
    assert not widget.web_search_switch.isEnabled()
    widget.stop_button.click()
    controller.cancel.assert_called_once()


def test_composer_quick_controls_do_not_overlap(page):
    widget, controller, app = page
    for width in (640, 1040):
        widget.resize(width, 800)
        app.processEvents()
        controls = (widget.model_combo, widget.intensity_combo, widget.web_search_switch)
        for left, right in zip(controls, controls[1:], strict=False):
            assert left.geometry().right() < right.geometry().left()


def test_settings_are_separate_cancel_safe_and_key_does_not_save_options(page):
    widget, controller, app = page
    assert widget.settings_panel.isAncestorOf(widget.auto_approve_switch)
    assert widget.api_panel.isAncestorOf(widget.key_input)
    assert not widget.settings_panel.isAncestorOf(widget.key_input)
    widget.settings_button.click()
    widget.auto_approve_switch.setChecked(True)
    widget.settings_panel.reject()
    controller.save_settings.assert_not_called()
    widget.settings_button.click()
    assert not widget.auto_approve_switch.isChecked()
    widget.auto_approve_switch.setChecked(True)
    widget.save_button.click()
    controller.save_settings.assert_called_once_with('v4', 'high', auto_approve=True)
    assert widget.settings_panel.isHidden()
    assert '自动同意' in widget.model_status.text()
    widget.api_button.click()
    widget.key_input.setText('do-not-retain-unsaved')
    widget.api_panel.reject()
    assert widget.key_input.text() == ''
    controller.save_key.assert_not_called()


def test_failed_save_restores_quick_controls_but_keeps_dialog_open(page):
    widget, controller, _ = page
    controller.save_settings.side_effect = lambda *args, **kwargs: False
    widget.model_combo.setCurrentIndex(1)
    assert widget.model_combo.currentData() == 'v4'
    widget.web_search_switch.setChecked(False)
    assert widget.web_search_switch.isChecked()
    widget.settings_button.click()
    widget.auto_approve_switch.setChecked(True)
    widget.save_button.click()
    assert not widget.settings_panel.isHidden()
    assert controller.settings['auto_approve'] is False
    widget.settings_panel.reject()
    widget.api_button.click()
    widget.key_input.setText('retry-key')
    controller.save_key.return_value = False
    widget.save_key_button.click()
    assert not widget.api_panel.isHidden() and widget.key_input.text() == 'retry-key'


def test_failed_key_deletion_stays_visible_in_api_dialog(page, monkeypatch):
    widget, controller, _ = page
    controller.settings['has_key'] = True
    widget.api_button.click()
    monkeypatch.setattr('zzz_od.gui.view.ai.remielle_chat_interface.MessageBox', Mock(return_value=Mock(exec=Mock(return_value=True))))
    def failed_delete():
        controller.status_text = '删除本地密钥失败，请检查目录权限'
        controller.status_is_error = True
        controller.error.emit(controller.status_text)
        return False
    controller.delete_key.side_effect = failed_delete
    widget._delete_key()
    assert not widget.api_panel.isHidden()
    assert widget.key_status.text() == controller.status_text
    assert controller.settings['has_key'] is True


def test_pet_and_main_share_settings_without_refresh_writing_them_back(page):
    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    widget, controller, app = page
    pet = PetChatWindow(controller)
    try:
        widget.model_combo.setCurrentIndex(1)
        assert pet.page.model_combo.currentData() == 'v4-pro'
        assert controller.save_settings.call_count == 1
        widget.settings_button.click()
        widget.auto_approve_switch.setChecked(True)
        widget.save_button.click()
        assert pet.page.auto_approve_switch.isChecked()
        assert '自动同意' in pet.page.model_status.text()
        assert controller.save_settings.call_count == 2
    finally:
        pet.close()
        pet.deleteLater()


@pytest.mark.parametrize('kind', ['team', 'flow'])
def test_answer_diagram_is_clickable_plain_text_and_keeps_selection_on_stream(page, kind):
    widget, controller, app = page
    data = {'id': 'a' * 32, 'kind': kind, 'title': '队伍分工' if kind == 'team' else '任务流程',
            'basis': '演示说明，不是实际账号或运行结果', 'items': [
                {'label': '准备', 'detail': '先核对配置。'},
                {'label': '<b>执行</b>', 'detail': '<script>只是普通文字</script>'}]}
    controller.busy = True
    controller.diagrams = [data]
    controller.diagrams_changed.emit()
    diagram = widget.transcript.items[-1].diagrams.cards[0]
    diagram.buttons[1].click()
    assert diagram.detail.text() == data['items'][1]['detail']
    assert diagram.detail.textFormat() == Qt.TextFormat.PlainText
    controller.delta.emit('点击步骤就能查看说明。')
    widget._flush_stream()
    assert widget.transcript.items[-1].diagrams.cards[0] is diagram
    assert diagram.buttons[1].isChecked()
    controller.send.assert_not_called()
    controller.approve.assert_not_called()


@pytest.mark.parametrize('kind', ['team', 'flow'])
def test_long_diagrams_fit_small_pet_and_both_themes(page, kind):
    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    _, controller, app = page
    controller.messages = [{'role': 'assistant', 'content': '可点选讲解。', 'state': 'complete',
        'diagrams': [{'id': 'long-demo', 'kind': kind, 'title': '标题' * 40, 'basis': '依据' * 150,
                      'items': [{'label': f'{i}' + '长名称' * 19, 'detail': '详细说明' * 200}
                                for i in range(3 if kind == 'team' else 8)]}]}]
    pet = PetChatWindow(controller)
    try:
        pet.resize(640, 660)
        pet.show()
        for theme in (Theme.LIGHT, Theme.DARK):
            setTheme(theme)
            app.processEvents()
            diagram = pet.page.transcript.items[-1].diagrams.cards[0]
            diagram.buttons[-1].click()
            app.processEvents()
            assert pet.page.minimumSizeHint().width() <= pet.page.width()
            assert diagram.width() <= pet.page.transcript.viewport().width()
            assert diagram.buttons[-1].isChecked()
            assert diagram.detail.text() == controller.messages[0]['diagrams'][0]['items'][-1]['detail']
    finally:
        pet.close()
        pet.deleteLater()


@pytest.mark.parametrize('message', ['请输入 1 到 8000 字的消息', '账户余额不足', '回答不能为空'])
def test_errors_are_visible_without_keyword_matching_and_survive_refresh(page, message):
    widget, controller, _ = page
    controller.status_is_error = True
    controller.status_text = message
    controller.error.emit(message)
    assert widget.activity_label.isVisible()
    controller.changed.emit()
    assert widget.activity_label.isVisible()
    assert widget.activity_label.text() == message
    controller.status_is_error = False
    controller.status_text = '我在，接着说吧。'
    controller.changed.emit()
    assert not widget.activity_label.isVisible()


def test_stream_plain_text_and_snapshot(page) -> None:
    widget, controller, app = page
    payload = '<a href="file:///secret">hello</a><script>bad()</script>'
    controller.delta.emit(payload)
    widget._flush_stream()
    assert payload in widget.transcript.toPlainText()
    controller.messages = [{'role': 'assistant', 'content': '完整回答', 'state': 'complete'}]
    controller.changed.emit()
    assert '完整回答' in widget.transcript.toPlainText()
    assert payload not in widget.transcript.toPlainText()


def test_sidebar_filters_and_drafts_are_isolated_by_account(page):
    widget, controller, app = page
    controller.conversations.append({'id': 'two', 'title': '日常安排'})
    controller.changed.emit()
    widget.history_panel.search.setText('日常')
    assert widget.history_panel.list.count() == 1
    assert widget.history_panel.list.item(0).text() == '日常安排'
    widget.input.setPlainText('会话一的草稿')
    controller.current_conversation_id = 'two'
    controller.changed.emit()
    assert widget.input.toPlainText() == ''
    widget.input.setPlainText('会话二的草稿')
    controller.current_conversation_id = 'one'
    controller.changed.emit()
    assert widget.input.toPlainText() == '会话一的草稿'
    controller.account_id = 2
    controller.changed.emit()
    assert widget.input.toPlainText() == ''


def test_stream_batches_chunks_and_tools_belong_to_the_assistant_message(page):
    widget, controller, app = page
    controller.busy = True
    controller.messages = [{'role': 'user', 'content': '看看任务', 'state': 'complete'}]
    controller.tool_steps = [{'id': 'r', 'name': 'get_account_state', 'title': '查看账号状态',
                              'state': 'failed', 'detail': '暂时不可用', 'commentary': '我先看看记录。'}]
    controller.changed.emit()
    for chunk in ('看', '到', '了'):
        controller.delta.emit(chunk)
    assert widget._stream_timer.isActive()
    widget._flush_stream()
    answer = widget.transcript.items[-1]
    assert answer.role == 'assistant'
    assert answer.tools._steps == controller.tool_steps
    assert answer.body.toPlainText() == '看到了'
    assert '我先看看记录。' in widget.transcript.toPlainText()


def test_invalid_question_submission_can_be_corrected_without_duplicate_send(page):
    widget, controller, app = page
    controller.pending_question = {'id': 'q', 'question': '选择时间', 'allow_custom': True,
                                   'options': [{'id': 'a', 'label': '早晨', 'description': ''},
                                               {'id': 'b', 'label': '晚上', 'description': ''}]}
    controller.question_requested.emit(controller.pending_question)
    controller.answer_question.return_value = False
    card = widget.question_card
    card.option_buttons[0].click()
    card.submit_button.click()
    assert card.submit_button.isEnabled()
    controller.answer_question.return_value = True
    card.submit_button.click()
    assert not card.submit_button.isEnabled()
    card.submit_button.click()
    assert controller.answer_question.call_count == 2


def test_empty_state_suggestions_only_fill_input_and_restore_stream(page) -> None:
    widget, controller, _ = page
    assert widget.history_stack.currentWidget() is widget.welcome
    widget.prompt_buttons[1].click()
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


def test_question_has_no_default_submission_supports_custom_and_shared_pet(page):
    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    widget, controller, app = page
    pending = {'id': 'question1', 'question': '什么时候运行？', 'allow_custom': True, 'options': [
        {'id': 'morning', 'label': '早晨', 'description': '每天九点'},
        {'id': 'evening', 'label': '晚上', 'description': '每天八点'}]}
    controller.pending_question = pending
    controller.question_requested.emit(pending)
    card = widget.question_card
    assert not card.isHidden() and not card.submit_button.isEnabled()
    card.option_buttons[0].click()
    assert card.submit_button.isEnabled()
    controller.answer_question.assert_not_called()
    card.submit_button.click()
    controller.answer_question.assert_called_once_with('question1', 'morning', '')
    pet = PetChatWindow(controller)
    try:
        assert pet.page.question_card.question_text.text() == pending['question']
        pet.page.question_card.custom_input.setText('下午两点')
        pet.page.question_card.custom_input.textEdited.emit('下午两点')
        pet.page.question_card.submit_button.click()
        controller.answer_question.assert_called_with('question1', None, '下午两点')
        controller.pending_question = None
        controller.question_requested.emit(None)
        assert card.isHidden() and pet.page.question_card.isHidden()
    finally:
        pet.close()
        pet.deleteLater()
        app.processEvents()


def test_source_button_opens_only_actual_tool_results_and_search_toggle_is_saved(page, monkeypatch):
    widget, controller, _ = page
    opened = Mock(return_value=True)
    monkeypatch.setattr('zzz_od.gui.view.ai.remielle_chat_interface.QDesktopServices.openUrl', opened)
    controller.delta.emit('[伪造来源](file:///private)')
    widget._flush_stream()
    assert widget.transcript.items[-1].sources.isHidden()
    controller.busy = True
    controller.sources = [{'id': 'web1', 'title': '<b>官方公告</b>', 'url': 'https://example.com/news',
                           'published_at': None, 'retrieved_at': '2026-12-04'}]
    controller.sources_changed.emit()
    sources = widget.transcript.items[-1].sources
    assert not sources.isHidden()
    sources.rows[0].click()
    assert opened.call_args.args[0].toString() == 'https://example.com/news'
    controller.sources[0]['url'] = 'file:///private'
    controller.sources_changed.emit()
    assert widget.transcript.items[-1].sources.isHidden()
    assert opened.call_count == 1
    controller.busy = False
    controller.busy_changed.emit(False)
    widget.web_search_switch.setChecked(False)
    assert controller.save_settings.call_args.kwargs['web_search'] is False


def test_busy_pet_fits_small_window_with_question_and_sources(page):
    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    _, controller, app = page
    controller.busy = True
    controller.pending_question = {'id': 'q', 'question': '什么时候运行？', 'allow_custom': True,
                                   'options': [{'id': 'a', 'label': '早晨', 'description': '每天九点'},
                                               {'id': 'b', 'label': '晚上', 'description': '每天八点'}]}
    controller.sources = [{'id': 'web1', 'title': '公告', 'url': 'https://example.com/news',
                           'published_at': None, 'retrieved_at': '2026-12-04'}]
    pet = PetChatWindow(controller)
    try:
        pet.resize(640, 660)
        pet.show()
        app.processEvents()
        assert not pet.page.settings_button.isEnabled()
        assert pet.page.minimumSizeHint().height() <= pet.page.height()
        assert pet.page.send_button.mapTo(pet, pet.page.send_button.rect().bottomRight()).y() < pet.height()
        assert pet.page.transcript.height() >= 110
    finally:
        pet.close()
        pet.deleteLater()


def test_stream_reset_keeps_history_but_discards_prior_tool_round_text(page):
    widget, controller, _ = page
    controller.messages = [{'role': 'user', 'content': '查询任务', 'state': 'complete'}]
    controller.changed.emit()
    controller.delta.emit('先去查查…')
    controller.stream_reset.emit()
    controller.delta.emit('最新结果。')
    widget._flush_stream()
    assert '查询任务' in widget.transcript.toPlainText()
    assert '先去查查' not in widget.transcript.toPlainText()
    assert widget.transcript.toPlainText().count('最新结果。') == 1


def test_long_external_titles_and_options_fit_pet_window(page):
    """网页标题和模型选项不能把桌宠对话窗撑出屏幕。"""
    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    _, controller, app = page
    controller.busy = True
    controller.pending_question = {'id': 'q', 'question': '请选一个时间。', 'allow_custom': True,
                                   'options': [{'id': 'a', 'label': '早晨' * 40, 'description': '说明' * 100},
                                               {'id': 'b', 'label': '晚上', 'description': ''}]}
    controller.sources = [{'id': 'web1', 'title': '很长的网页标题' * 40, 'url': 'https://example.com/news',
                           'published_at': None, 'retrieved_at': '2026-12-04'}]
    pet = PetChatWindow(controller)
    try:
        pet.resize(640, 660)
        pet.show()
        app.processEvents()
        pet.page.question_card.option_buttons[0].click()
        app.processEvents()
        assert pet.width() == 640
        assert pet.page.minimumSizeHint().width() <= pet.page.width()
        assert pet.page.question_card.submit_button.mapTo(pet, pet.page.question_card.submit_button.rect().bottomRight()).x() < pet.width()
        assert pet.page.question_card.option_buttons[0].isChecked()
        assert controller.pending_question['options'][0]['label'] in pet.page.question_card.option_buttons[0].findChild(QLabel).text()
        assert controller.sources[0]['title'] in pet.page.transcript.items[-1].sources.rows[0].toolTip()
    finally:
        pet.close()
        pet.deleteLater()


def test_small_pet_question_does_not_overlap_with_chinese_font(page):
    """真实中文字体的行高大于 offscreen 的默认字形，卡片仍需完整容纳。"""
    from pathlib import Path

    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow
    _, controller, app = page
    font_path = Path('C:/Windows/Fonts/msyh.ttc')
    if not font_path.is_file():
        pytest.skip('此项检查需要 Windows 中文字体')
    original_font, original_families = app.font(), fontFamilies()
    font_id = QFontDatabase.addApplicationFont(str(font_path))
    setFontFamilies(['Microsoft YaHei', 'Microsoft YaHei UI', 'Segoe UI'])
    app.setFont(QFont('Microsoft YaHei', 10))
    controller.busy = True
    controller.pending_question = {'id': 'q', 'question': '每天什么时候运行日常任务比较合适？', 'allow_custom': True,
                                   'options': [{'id': 'a', 'label': '早晨 09:00', 'description': '早上运行'},
                                               {'id': 'b', 'label': '晚上 20:00', 'description': '电脑和小助手需要保持开启。'}]}
    controller.sources = [{'id': 'web1', 'title': '官方资料', 'url': 'https://example.com/news',
                           'published_at': None, 'retrieved_at': '2026-12-04'}]
    pet = PetChatWindow(controller)
    try:
        pet.resize(640, 660)
        pet.show()
        card = pet.page.question_card
        card.option_buttons[1].click()
        pet.page.input.setPlainText('稍后发送的草稿')
        app.processEvents()
        assert pet.page.input.isHidden()
        assert card.question_text.geometry().bottom() < card.option_buttons[0].geometry().top()
        assert card.option_buttons[1].geometry().bottom() < card.submit_button.geometry().top()
        assert card.submit_button.geometry().bottom() < card.height()
        assert pet.page.minimumSizeHint().height() <= pet.page.height()
        controller.pending_question = None
        controller.question_requested.emit(None)
        assert not pet.page.input.isHidden()
        assert pet.page.input.toPlainText() == '稍后发送的草稿'
    finally:
        pet.close()
        pet.deleteLater()
        app.setFont(original_font)
        setFontFamilies(original_families)
        QFontDatabase.removeApplicationFont(font_id)


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_task_actions_preserve_original_indexes_in_both_windows(page, theme):
    from zzz_od.gui.dialog.pet_chat_window import PetChatWindow

    widget, controller, app = page
    setTheme(theme)
    message = task_message('running')
    message['task_receipt']['report_id'] = 'report'
    controller.messages = [message]
    controller.changed.emit()
    pet = PetChatWindow(controller)
    pet.resize(520, 650)
    pet.show()
    app.processEvents()
    try:
        for view in (widget, pet.page):
            receipt = view.transcript.items[0].receipt
            receipt.toggle.click()
            assert receipt.rows[1].retry_button is None
        updated = task_message()
        updated['task_receipt']['report_id'] = 'report'
        controller.messages[0] = updated
        controller.receipt_changed.emit(updated)
        app.processEvents()
        for view in (widget, pet.page):
            receipt = view.transcript.items[0].receipt
            receipt.attention.click()
            app.processEvents()
            assert receipt.rows[0].isHidden()
            row = receipt.rows[1]
            assert row.retry_button.isVisible() and row.settings_button.isVisible()
            assert row.retry_button.geometry().right() < row.width()
            row.settings_button.click()
            controller.request_task_action.assert_called_with('1:one', 'a' * 32, 1, 'open_task_settings')
            row.retry_button.click()
            controller.request_task_action.assert_called_with('1:one', 'a' * 32, 1, 'retry_task_item')
            controller.busy_changed.emit(True)
            assert not row.retry_button.isEnabled()
            controller.busy_changed.emit(False)
            assert row.retry_button.isEnabled()
        assert controller.request_task_action.call_count == 4
        controller.send.assert_not_called()
    finally:
        pet.close()
        pet.deleteLater()
        setTheme(Theme.LIGHT)
        app.processEvents()


def test_task_actions_hide_for_legacy_receipts_and_normal_skips(page):
    widget, controller, app = page
    legacy, normal = task_message(), task_message(request_id='b' * 32)
    normal['task_receipt']['report_id'] = 'r'
    normal['task_receipt']['tasks'][1]['status'] = '本周期已完成'
    controller.messages = [legacy, normal]
    controller.changed.emit()
    for item in widget.transcript.items:
        item.receipt.toggle.click()
        app.processEvents()
        assert all(row.retry_button is None and row.settings_button is None
                   for row in item.receipt.rows)
