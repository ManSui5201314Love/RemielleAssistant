"""公开游戏图片异步加载；米游社凭据不会进入图片请求和缓存。"""
from __future__ import annotations

from collections import OrderedDict, deque
from time import monotonic

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QObject,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QImage, QImageReader
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkDiskCache,
    QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import CaptionLabel

from one_dragon.utils import os_utils
from zzz_od.gui.widgets.remielle_theme import DARK_PALETTE, LIGHT_PALETTE
from zzz_od.miyoushe.item_images import public_image_url

MAX_IMAGE_BYTES = 4 * 1024 * 1024


def decode_image(data: bytes) -> QImage:
    """先检查压缩体积、格式和像素数，再解码到展示所需大小。"""
    if not data or len(data) > MAX_IMAGE_BYTES:
        return QImage()
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    size = reader.size()
    if (bytes(reader.format()).lower() not in {b'png', b'jpeg', b'webp'}
            or not size.isValid() or max(size.width(), size.height()) > 4096):
        return QImage()
    reader.setScaledSize(size.scaled(512, 512, Qt.AspectRatioMode.KeepAspectRatio))
    return reader.read()


class MiyousheImages(QObject):
    """共享四路下载、有限缓存和失败退避，不阻塞界面，也不跟随外部重定向。"""

    ready = Signal(str, QImage)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('miyoushePublicImages')
        self.manager = QNetworkAccessManager(self)
        disk = QNetworkDiskCache(self)
        disk.setCacheDirectory(os_utils.get_path_under_work_dir('.log', 'cache', 'miyoushe-images'))
        disk.setMaximumCacheSize(32 * 1024 * 1024)
        self.manager.setCache(disk)
        self._cache: OrderedDict[str, QImage] = OrderedDict()
        self._failures: OrderedDict[str, float] = OrderedDict()
        self._pending: set[str] = set()
        self._queue: deque[str] = deque()
        self._active: dict[QNetworkReply, tuple[str, bytearray]] = {}

    @classmethod
    def shared(cls) -> MiyousheImages:
        app = QApplication.instance()
        current = app.findChild(cls, 'miyoushePublicImages')
        return current if current is not None else cls(app)

    def get(self, url: str) -> QImage | None:
        if not public_image_url(url):
            return None
        if url in self._cache:
            self._cache.move_to_end(url)
            return self._cache[url]
        if monotonic() - self._failures.get(url, -1000) < 60:
            return None
        if url not in self._pending and len(self._pending) < 200:
            self._pending.add(url)
            self._queue.append(url)
            self._start_next()
        return None

    def _start_next(self) -> None:
        while self._queue and len(self._active) < 4:
            url = self._queue.popleft()
            request = QNetworkRequest(QUrl(url))
            request.setTransferTimeout(8000)
            request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                                 QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
            request.setAttribute(QNetworkRequest.Attribute.CookieLoadControlAttribute,
                                 QNetworkRequest.LoadControl.Manual)
            request.setAttribute(QNetworkRequest.Attribute.CookieSaveControlAttribute,
                                 QNetworkRequest.LoadControl.Manual)
            request.setRawHeader(b'Accept', b'image/png,image/webp,image/jpeg')
            reply = self.manager.get(request)
            deadline = QTimer(reply)
            deadline.setSingleShot(True)
            deadline.timeout.connect(reply.abort)
            reply.finished.connect(deadline.stop)
            deadline.start(12_000)
            self._active[reply] = (url, bytearray())
            reply.readyRead.connect(lambda current=reply: self._read(current))
            reply.finished.connect(lambda current=reply: self._finished(current))

    def _read(self, reply: QNetworkReply) -> None:
        _, data = self._active[reply]
        length = reply.header(QNetworkRequest.KnownHeaders.ContentLengthHeader)
        if (isinstance(length, int) and length > MAX_IMAGE_BYTES
                or len(data) + reply.bytesAvailable() > MAX_IMAGE_BYTES):
            data.clear()
            if reply.isRunning():
                reply.abort()
            return
        data.extend(bytes(reply.readAll()))

    def _finished(self, reply: QNetworkReply) -> None:
        self._read(reply)
        url, data = self._active.pop(reply)
        success = (reply.error() == QNetworkReply.NetworkError.NoError
                   and reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) == 200)
        image = decode_image(bytes(data)) if success else QImage()
        self._pending.discard(url)
        if not image.isNull():
            self._cache[url] = image
            while len(self._cache) > 48:
                self._cache.popitem(last=False)
            self._failures.pop(url, None)
        else:
            self._failures[url] = monotonic()
            while len(self._failures) > 128:
                self._failures.popitem(last=False)
        reply.deleteLater()
        self.ready.emit(url, image)
        self._start_next()


class MiyoushePicture(CaptionLabel):
    """切换展示目标立即清空旧图，迟到的下载结果只更新同一来源。"""

    def __init__(self, parent: QWidget | None = None, *, size: QSize | None = None) -> None:
        super().__init__(parent)
        self.setText('图片未知')
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedSize(size or QSize(88, 88))
        self.setTextColor(LIGHT_PALETTE.muted, DARK_PALETTE.muted)
        self.source: str = ''
        self.image: QImage = QImage()
        self.loader = MiyousheImages.shared()
        self.loader.ready.connect(self._loaded)

    def set_source(self, url: str, name: str = '') -> None:
        self.setAccessibleName(f'{name}图片')
        if url == self.source:
            if url and self.image.isNull():
                result = self.loader.get(url)
                if result is not None:
                    self._loaded(url, result)
            return
        self.source = public_image_url(url)
        self.image = QImage()
        self.clear()
        self.setText('加载中' if self.source else '图片未知')
        result = self.loader.get(self.source)
        if result is not None:
            self._loaded(self.source, result)

    def _loaded(self, url: str, image: QImage) -> None:
        if not url or url != self.source:
            return
        from PySide6.QtGui import QPixmap

        self.image = image
        if image.isNull():
            self.setText('图片未知')
        else:
            self.setPixmap(QPixmap.fromImage(image).scaled(
                self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
