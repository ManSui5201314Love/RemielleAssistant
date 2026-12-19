"""离线生成最小 PMX 测试网格，模型与贴图均为测试自建。"""
import os
import struct
import time

import numpy as np
import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from remielle_core.pmx import render, texture_path
from remielle_core.vision import native
from zzz_od.gui.widgets.remielle_card import RemielleStage
from zzz_od.gui.widgets.remielle_mascot import RemielleMascot
from zzz_od.gui.widgets.remielle_model import Wardrobe, load_texture


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def model(tmp_path, bad=False):
    path = tmp_path / 'preview.pmx'
    data = b'PMX ' + struct.pack('<f9B', 2, 8, 1, 0, 1, 1, 1, 1, 1, 1) + bytes(16)
    data += struct.pack('<i', 3)
    for x, y in ((-1, 0), (0, 2), (1, 0)):
        data += struct.pack('<8fBBf', x, y, 0, 0, 0, -1, 0, 0, 0, 0, 1.)
    data += struct.pack('<i3B', 3, 0, 1, 255 if bad else 2)
    data += struct.pack('<ii', 1, 5) + b'a.png' + struct.pack('<i', 1)
    data += bytes(8) + struct.pack('<4f', 1, 1, 1, 1) + bytes(49)
    data += bytes([0, 255, 0, 1, 0]) + bytes(4) + struct.pack('<i', 3)
    path.write_bytes(data)
    image = QImage(4, 4, QImage.Format.Format_RGBA8888)
    image.fill(QColor('#f24a56'))
    assert image.save(str(tmp_path / 'a.png'))
    return path


def test_texture_paths_cannot_escape(tmp_path):
    for name in ('../private.png', 'C:/private.png', 'a.bat', 'file:stream.png', '//server/dir/file.jpg'):
        with pytest.raises(ValueError):
            texture_path(tmp_path, name)


@pytest.mark.skipif(native is None, reason='纯 Python 安装使用原始插画')
def test_project_texture_and_reject_invalid_indices(tmp_path, app):
    frame = render(model(tmp_path), load_texture, bust=False)
    assert frame.shape == (512, 512, 4)
    assert list(frame[256, 256]) == [242, 74, 86, 255]
    assert not frame[1, 1].any()
    with pytest.raises(ValueError):
        render(model(tmp_path, True), load_texture, bust=True)
    with pytest.raises(ValueError):
        native.paint_layer(frame, np.zeros((512, 512), np.float32), np.ones((3, 6), np.float32),
                           np.array([0, 1, -1], np.int32), frame, 1.)


def wait_for_jobs(app, wardrobe):
    end = time.monotonic() + 5
    while wardrobe._jobs and time.monotonic() < end:
        app.processEvents()
        QTest.qWait(10)
    assert not wardrobe._jobs


def test_secret_hidden_in_normal_selection(tmp_path, app):
    owner = QWidget()
    wardrobe = Wardrobe(tmp_path / 'models.json', owner)
    menu = QMenu(owner)
    wardrobe.populate('home', menu)
    assert not any('泳装' in a.text() for a in menu.actions())
    for _ in range(6):
        wardrobe.tap('home')
    menu.clear()
    wardrobe.populate('home', menu)
    assert any('泳装' in a.text() for a in menu.actions())


@pytest.mark.skipif(native is None, reason='纯 Python 安装使用原始插画')
def test_two_views_cancel_revert_and_temporary_look(tmp_path, app):
    owner = QWidget()
    config = tmp_path / 'models.json'
    wardrobe = Wardrobe(config, owner)
    hero = RemielleStage(owner)
    sprite = RemielleMascot(owner)
    wardrobe.attach('home', hero, RemielleMascot(owner))
    wardrobe.attach('pet', sprite, sprite)
    path = model(tmp_path)
    wardrobe.refresh('home', ('white', path))
    wait_for_jobs(app, wardrobe)
    assert not hero._model.isNull() and sprite.model.isNull()
    wardrobe.select('pet', 'auto')
    wait_for_jobs(app, wardrobe)
    assert not sprite.model.isNull()
    wardrobe.turn('pet')
    wardrobe.select('pet', 'off')
    wait_for_jobs(app, wardrobe)
    assert sprite.model.isNull()
    previous = config.read_bytes()
    wardrobe.refresh('pet', ('secret', path))
    wait_for_jobs(app, wardrobe)
    assert not sprite.model.isNull() and config.read_bytes() == previous
    assert Wardrobe(config, owner).modes == {'home': 'auto', 'pet': 'off'}
    wardrobe.select('pet', 'off')
    wardrobe.forget('white')
    assert sprite.model.isNull() and hero._model.isNull()
    assert not wardrobe.files
