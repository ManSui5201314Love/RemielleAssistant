"""当前页面的尺寸约束不受隐藏页面影响，旧窗口保持原有策略。"""

import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from one_dragon_qt.windows.window import PhosStackedWidget


@pytest.fixture(scope='module')
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


class SizedPage(QWidget):
    def minimumSizeHint(self) -> QSize:
        return QSize(320, 240)

    def sizeHint(self) -> QSize:
        return QSize(520, 380)


def test_current_page_policy_releases_hidden_page_constraint(app):
    window = QWidget()
    layout = QVBoxLayout(window)
    stack = PhosStackedWidget(window)
    layout.addWidget(stack)
    small, wide = SizedPage(), SizedPage()
    wide.setMinimumSize(1100, 700)
    stack.addWidget(small)
    stack.addWidget(wide)
    stack.set_current_page_size_enabled(True)
    window.show()
    try:
        app.processEvents()
        window.resize(640, 480)
        app.processEvents()
        assert window.size() == QSize(640, 480)
        assert stack.minimumSizeHint() == QSize(320, 240)
        assert stack.sizeHint() == QSize(520, 380)
        stack.setCurrentWidget(wide)
        app.processEvents()
        assert window.minimumWidth() >= 1100
        stack.setCurrentWidget(small)
        app.processEvents()
        window.resize(640, 480)
        app.processEvents()
        assert window.size() == QSize(640, 480)
        small.setMinimumSize(720, 500)
        # 内层布局请求会继续投递外层窗口的布局更新。
        app.processEvents()
        app.processEvents()
        assert window.minimumWidth() >= 720
    finally:
        window.close()


def test_empty_stack_and_default_policy_still_support_old_windows(app):
    stack = PhosStackedWidget()
    try:
        original_minimum = stack.minimumSizeHint()
        stack.set_current_page_size_enabled(True)
        assert stack.minimumSizeHint() == original_minimum
        stack.set_current_page_size_enabled(False)
        stack.addWidget(SizedPage())
        wide = SizedPage()
        wide.setMinimumSize(1100, 700)
        stack.addWidget(wide)
        stack.show()
        app.processEvents()
        assert stack.minimumSizeHint().width() >= 1100
        stack.set_current_page_size_enabled(True)
        assert stack.minimumSizeHint().width() == 320
        stack.set_current_page_size_enabled(False)
        assert stack.minimumSizeHint().width() >= 1100
    finally:
        stack.close()
