from pathlib import Path

from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import (
    QCloseEvent,
    QHideEvent,
    QMovie,
    QPainter,
    QPaintEvent,
    QShowEvent,
)
from PySide6.QtWidgets import QWidget
from qfluentwidgets import isDarkTheme, qconfig

from one_dragon.utils.os_utils import get_work_dir


class RemielleMascot(QWidget):
    """使用原始双人 GIF，按主题绘制对应角色，不生成修改版素材。"""

    def __init__(self, parent: QWidget | None = None, asset_path: Path | None = None) -> None:
        super().__init__(parent)
        path = asset_path or Path(get_work_dir()) / 'assets/ui/remielle/seseren-black-white.gif'
        self.movie: QMovie = QMovie(str(path), parent=self)
        self.movie.setCacheMode(QMovie.CacheMode.CacheAll)
        self.movie.frameChanged.connect(self._frame_changed)
        qconfig.themeChangedFinished.connect(self.update)
        self.setMinimumSize(100, 150)
        self.setMaximumSize(200, 260)
        self.setAccessibleName('蕾米埃尔：深色黑衣形态，浅色白衣形态')
        self.movie.jumpToFrame(0)

    def sizeHint(self) -> QSize:
        return QSize(160, 230)

    def _frame_changed(self, frame: int) -> None:
        self.update()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self.movie.isValid():
            self.movie.start()
            self.movie.setPaused(False)

    def hideEvent(self, event: QHideEvent) -> None:
        self.movie.setPaused(True)
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.movie.stop()
        super().closeEvent(event)

    def source_rect(self) -> QRectF:
        """去掉顶部共享爱心，保留当前主题一侧的原始像素。"""
        return QRectF(0 if isDarkTheme() else 250, 135, 250, 365)

    def paintEvent(self, event: QPaintEvent) -> None:
        frame = self.movie.currentPixmap()
        if frame.isNull():
            return
        source = self.source_rect()
        scale = min(self.width() / source.width(), self.height() / source.height())
        width, height = source.width() * scale, source.height() * scale
        target = QRectF((self.width() - width) / 2, self.height() - height, width, height)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(target, frame, source)
