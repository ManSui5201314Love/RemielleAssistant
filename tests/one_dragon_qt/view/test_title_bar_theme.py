"""标题栏图标在主题切换、壁纸模式和下载状态变化后仍可辨认。"""

import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import Theme, setTheme

from one_dragon_qt.windows.window import PhosTitleBar


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def icon_brightness(button):
    bitmap = button.icon().pixmap(16, 16).toImage()
    pixels = [bitmap.pixelColor(x, y) for y in range(bitmap.height())
              for x in range(bitmap.width()) if bitmap.pixelColor(x, y).alpha() > 128]
    assert pixels, '图标必须包含可见像素'
    return sum(color.lightness() for color in pixels) / len(pixels)


def test_action_icons_follow_light_dark_and_home_mode(app):
    setTheme(Theme.LIGHT)
    window = QWidget()
    bar = PhosTitleBar(window)
    try:
        assert icon_brightness(bar.downloadQueueButton) < 100
        assert not bar.questionButton.icon().isNull()
        setTheme(Theme.DARK)
        app.processEvents()
        assert icon_brightness(bar.downloadQueueButton) > 200
        assert icon_brightness(bar.questionButton) > 200
        bar.set_download_queue_counts(2, 0)
        assert bar.downloadQueueButton.text() == '下载 2'
        assert icon_brightness(bar.downloadQueueButton) > 200
        setTheme(Theme.LIGHT)
        app.processEvents()
        assert icon_brightness(bar.downloadQueueButton) < 100
        bar.set_home_mode(True)
        assert icon_brightness(bar.downloadQueueButton) > 200
        bar.set_home_mode(False)
        assert icon_brightness(bar.downloadQueueButton) < 100
    finally:
        bar.close()
        window.close()
        setTheme(Theme.LIGHT)
