"""对话组件的安全渲染、滚动及键盘交互回归。"""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


def test_markdown_has_formatting_but_cannot_load_html_or_image_resources():
    from zzz_od.gui.widgets.chat_message import ChatMessage
    app = QApplication.instance() or QApplication([])
    message = ChatMessage('assistant')
    message.set_message({'role': 'assistant', 'content': '**任务结果**\n\n<a href="file:///private">私有链接</a>\n\n![图片](file:///private/image.png)'})
    message.resize(600, 300)
    message.show()
    app.processEvents()
    try:
        assert '任务结果' in message.body.toPlainText()
        assert '<a href=' in message.body.toPlainText()
        assert '**任务结果**' not in message.body.toPlainText()
        assert message.body.loadResource(2, 'file:///private/image.png') is None
        assert not message.body.openExternalLinks()
        message.copy_button.click()
        assert QApplication.clipboard().text().startswith('**任务结果**')
    finally:
        message.close()


def test_enter_sends_shift_enter_inserts_newline_and_ime_confirmation_does_not_send():
    from PySide6.QtGui import QInputMethodEvent

    from zzz_od.gui.widgets.chat_message import ChatComposer
    app = QApplication.instance() or QApplication([])
    editor = ChatComposer()
    sent = []
    editor.submitted.connect(lambda: sent.append(editor.toPlainText()))
    editor.show()
    editor.setPlainText('第一行')
    editor.moveCursor(editor.textCursor().MoveOperation.End)
    QTest.keyClick(editor, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert editor.toPlainText() == '第一行\n'
    QTest.keyClick(editor, Qt.Key.Key_Return)
    assert sent == ['第一行\n']
    QApplication.sendEvent(editor, QInputMethodEvent('拼音候选', []))
    QTest.keyClick(editor, Qt.Key.Key_Return)
    assert sent == ['第一行\n']
    editor.close()
    app.processEvents()


def test_stream_update_preserves_scroll_when_reading_history():
    from zzz_od.gui.widgets.chat_message import ChatTranscript
    app = QApplication.instance() or QApplication([])
    transcript = ChatTranscript()
    transcript.resize(640, 440)
    transcript.show()
    history = [{'role': 'assistant', 'content': f'第 {number} 条\n\n' + '较长的任务记录。' * 40} for number in range(12)]
    transcript.set_messages(history, '新的内容')
    QTest.qWait(30)
    bar = transcript.verticalScrollBar()
    assert bar.maximum() > 100
    bar.setValue(80)
    transcript.set_messages(history, '新的内容又增加了')
    QTest.qWait(30)
    assert bar.value() == 80
    assert transcript.jump_button.isVisible()
    transcript.jump_button.click()
    QTest.qWait(30)
    assert bar.value() == bar.maximum()
    transcript.close()
    app.processEvents()


def test_markdown_keeps_code_symbols_and_blockquotes():
    from zzz_od.gui.widgets.chat_message import ChatMessage
    app = QApplication.instance() or QApplication([])
    message = ChatMessage('assistant')
    message.set_message({'content': '```python\nif a < b and c > d:\n    return a & b\n```\n\n`a < b && c > d`\n\n> 引用原文'})
    text = message.body.toPlainText()
    assert 'if a < b and c > d:' in text
    assert 'a < b && c > d' in text
    assert '&lt;' not in text and '&amp;' not in text
    assert '> 引用原文' not in text and '引用原文' in text
    message.close()
    app.processEvents()


def test_long_history_finishes_at_latest_and_prepend_keeps_reading_anchor():
    from zzz_od.gui.widgets.chat_message import ChatTranscript
    app = QApplication.instance() or QApplication([])
    transcript = ChatTranscript()
    transcript.resize(640, 440)
    transcript.show()
    history = [{'role': 'assistant', 'content': f'{number}\n\n' + 'record ' * 40} for number in range(100)]
    transcript.set_messages(history, identity='long')
    QTest.qWait(120)
    bar = transcript.verticalScrollBar()
    assert bar.value() == bar.maximum()
    bar.setValue(0)
    previous_message = transcript.items[0]._content
    previous_offset = transcript.items[0].y() - bar.value()
    transcript._older()
    QTest.qWait(120)
    previous = next(item for item in transcript.items if item._content == previous_message)
    assert abs(previous.y() - bar.value() - previous_offset) <= 2
    transcript.close()
    app.processEvents()
