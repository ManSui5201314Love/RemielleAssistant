"""验证整个助手的托盘生命周期，不依赖 CI 的真实通知区。"""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QWidget

from zzz_od.gui import system_tray


class FakeTray(QObject):
    activated = Signal(QSystemTrayIcon.ActivationReason)
    ActivationReason = QSystemTrayIcon.ActivationReason
    available = True

    def __init__(self, icon, parent):
        super().__init__(parent)
        self.visible = False
        self.tooltip = ''

    @classmethod
    def isSystemTrayAvailable(cls):
        return cls.available

    def setToolTip(self, text):
        self.tooltip = text

    def setContextMenu(self, menu):
        self.menu = menu

    def setVisible(self, visible):
        self.visible = visible

    def isVisible(self):
        return self.visible


def test_minimize_restore_and_actions_belong_to_whole_assistant(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(system_tray, 'QSystemTrayIcon', FakeTray)
    FakeTray.available = True
    window = QWidget()
    window.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
    tray = system_tray.ApplicationTray(window)
    calls = []
    tray.chat_requested.connect(lambda: calls.append('chat'))
    tray.pet_requested.connect(lambda: calls.append('pet'))
    tray.quit_requested.connect(lambda: calls.append('quit'))
    window.showMaximized()
    app.processEvents()
    window.showMinimized()
    app.processEvents()
    app.processEvents()
    assert window.isHidden() and tray.icon.isVisible()
    assert '蕾米埃尔小助手' in tray.icon.tooltip
    tray.icon.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    app.processEvents()
    assert window.isVisible() and window.isMaximized()
    assert not window.isMinimized()
    tray.chat_action.trigger()
    tray.pet_action.trigger()
    tray.quit_action.trigger()
    assert calls == ['chat', 'pet', 'quit']
    tray.shutdown()
    assert not tray.icon.isVisible()
    window.close()


def test_missing_tray_keeps_window_reachable_from_taskbar(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(system_tray, 'QSystemTrayIcon', FakeTray)
    FakeTray.available = False
    window = QWidget()
    window.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
    tray = system_tray.ApplicationTray(window)
    window.show()
    app.processEvents()
    window.showMinimized()
    app.processEvents()
    app.processEvents()
    assert window.isMinimized() and not window.isHidden()
    assert not tray.icon.isVisible()
    tray.restore()
    assert window.isVisible() and not window.isMinimized()
    tray.shutdown()
    window.close()
