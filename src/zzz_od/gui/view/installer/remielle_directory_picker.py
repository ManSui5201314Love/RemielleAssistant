"""安装路径页使用产品外观，原路径校验、复制进度及失败反馈保持不变。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QIcon, QResizeEvent
from PySide6.QtWidgets import QWidget
from qfluentwidgets import FluentIcon, PixmapLabel

from one_dragon.utils.os_utils import get_resource_path
from one_dragon_qt.app.directory_picker import (
    DirectoryPickerInterface,
    DirectoryPickerWindow,
)
from one_dragon_qt.services.styles_manager import OdQtStyleSheet
from one_dragon_qt.windows.window import PhosTitleBar
from zzz_od.branding import APP_ICON, APP_TITLE
from zzz_od.gui.view.installer.remielle_installer_interface import RemielleInstallBanner
from zzz_od.gui.widgets.remielle_background import install_remielle_background
from zzz_od.gui.widgets.remielle_theme import apply_primary_skin


class RemielleDirectoryPickerInterface(DirectoryPickerInterface):
    """将既有路径与进度组件放进统一品牌页面。"""

    def _init_ui(self) -> None:
        super()._init_ui()
        apply_primary_skin(self.confirm_btn)
        layout = self.layout()
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(18)
        for icon in self.findChildren(PixmapLabel):
            icon.hide()
        layout.removeWidget(self.language_btn)
        layout.insertWidget(0, self.language_btn, 0)
        layout.insertWidget(1, RemielleInstallBanner('为小助手选一个常驻的地方。', self))


class RemielleDirectoryPickerWindow(DirectoryPickerWindow):
    """保持安装器的模态执行与资源搬运接口。"""

    def __init__(self, parent: QWidget | None = None, icon_path: str | Path | None = None,
                 installer_dir: str = '') -> None:
        icon_path = str(icon_path) if icon_path else get_resource_path('assets', 'ui', APP_ICON)
        super().__init__(parent=parent, icon_path=icon_path, installer_dir=installer_dir)
        self.setTitleBar(PhosTitleBar(self))
        self.titleBar.downloadQueueButton.hide()
        self.titleBar.questionButton.hide()
        self.setWindowTitle(f'{APP_TITLE} · 安装')
        if icon_path:
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(820, 610)
        self.areaWidget.setObjectName('areaWidget')
        self.stackedWidget.setObjectName('StackedWidget')
        self.titleBar.setObjectName('TitleBar')
        OdQtStyleSheet.TITLE_BAR.apply(self.titleBar)
        self.background = install_remielle_background(self)
        self.titleBar.setGeometry(0, 0, self.width(), 32)
        self.titleBar.show()

    def create_sub_interface(self) -> None:
        self.picker_interface = RemielleDirectoryPickerInterface(self, self.icon_path, self.installer_dir)
        self.addSubInterface(self.picker_interface, FluentIcon.FOLDER_ADD, '')

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        title = getattr(self, 'titleBar', None)
        if title is not None:
            title.setGeometry(0, 0, self.width(), 32)
