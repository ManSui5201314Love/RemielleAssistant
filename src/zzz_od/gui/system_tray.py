"""整个助手的托盘入口，不接管任务或对话的运行状态。"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QWindowStateChangeEvent
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget
from qfluentwidgets import isDarkTheme, qconfig

from zzz_od.branding import APP_NAME, APP_VERSION
from zzz_od.gui.widgets.remielle_theme import skin_palette


class ApplicationTray(QObject):
    """主窗口拥有一个托盘，真正退出后才移除图标。"""

    chat_requested = Signal()
    pet_requested = Signal()
    quit_requested = Signal()

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.window: QWidget = window
        self._closed: bool = False
        self._was_maximized: bool = False
        self.icon: QSystemTrayIcon = QSystemTrayIcon(window.windowIcon(), self)
        self.icon.setToolTip(f'{APP_NAME} · {APP_VERSION}')
        self.menu: QMenu = QMenu(window)
        self.restore_action: QAction = self.menu.addAction('打开蕾米埃尔小助手', self.restore)
        self.chat_action: QAction = self.menu.addAction('和蕾米埃尔聊聊', self.chat_requested.emit)
        self.pet_action: QAction = self.menu.addAction('显示桌宠', self.pet_requested.emit)
        self.menu.addSeparator()
        self.quit_action: QAction = self.menu.addAction('退出蕾米埃尔小助手', self.quit_requested.emit)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)
        self.icon.setVisible(QSystemTrayIcon.isSystemTrayAvailable())
        window.installEventFilter(self)
        qconfig.themeChangedFinished.connect(self._apply_theme)
        self._apply_theme()

    def _apply_theme(self) -> None:
        """系统菜单使用助手当前主题的背景和文字颜色。"""
        palette = skin_palette()
        foreground = '#261d37' if isDarkTheme() else '#ffffff'
        self.menu.setStyleSheet(
            f'QMenu {{ background: {palette.panel_top}; color: {palette.text}; '
            f'border: 1px solid {palette.edge}; border-radius: 8px; padding: 6px; }} '
            'QMenu::item { padding: 8px 24px; border-radius: 4px; } '
            f'QMenu::item:selected {{ background: {palette.violet}; color: {foreground}; }}')

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        """普通点击恢复主窗口，右键留给系统显示菜单。"""
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """窗口完成最小化后再隐藏，处理快速恢复与托盘不可用的情况。"""
        if (not self._closed and watched is self.window
                and isinstance(event, QWindowStateChangeEvent)
                and event.type() == QEvent.Type.WindowStateChange and self.window.isMinimized()):
            self._was_maximized = bool(event.oldState() & Qt.WindowState.WindowMaximized)
            QTimer.singleShot(0, self._hide_if_minimized)
        return super().eventFilter(watched, event)

    def _hide_if_minimized(self) -> None:
        """没有可找回窗口的托盘图标时，保留任务栏入口。"""
        if (not self._closed and self.window.isMinimized()
                and QSystemTrayIcon.isSystemTrayAvailable() and self.icon.isVisible()):
            self.window.hide()

    def restore(self) -> None:
        """按最小化前的状态恢复，并激活整个助手主窗口。"""
        if self._closed:
            return
        if self._was_maximized or self.window.isMaximized():
            self.window.showMaximized()
        else:
            self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def shutdown(self) -> None:
        """只在主程序真正接受关闭后清理托盘。"""
        self._closed = True
        self.menu.close()
        self.icon.setVisible(False)
        self.window.removeEventFilter(self)
