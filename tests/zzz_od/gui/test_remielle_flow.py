"""主窗口只保留一份渐变时钟。颜色变化限于标题，原图、正文和布局保持稳定。"""
import os
from math import pi

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import Theme, qconfig, setTheme

from zzz_od.gui.widgets import remielle_background as background
from zzz_od.gui.widgets.remielle_card import RemielleStage


@pytest.fixture
def surface(monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = QWidget()
    window.resize(990, 560)
    area = QWidget(window)
    area.resize(window.size())
    backdrop = background.RemielleBackground(area)
    stage = RemielleStage(area)
    stage.setGeometry(20, 26, 950, 184)
    monkeypatch.setattr(background.preferences, 'reduce_motion', lambda: False)
    monkeypatch.setattr(background.preferences, 'increase_contrast', lambda: False)
    monkeypatch.setattr(window, 'isActiveWindow', lambda: True)
    window.show()
    app.processEvents()
    backdrop.bind_stage(stage)
    original = qconfig.theme
    yield app, window, backdrop, stage
    window.close()
    setTheme(original, save=False)
    app.processEvents()


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_only_top_changes_without_reloading_portrait_or_moving_widgets(surface, theme):
    app, _, backdrop, stage = surface
    setTheme(theme, save=False)
    app.processEvents()
    backdrop._clock.stop()
    before = stage.geometry()
    stage.set_phase(0.)
    first = stage.grab().toImage()
    cached = stage._background.cacheKey()
    stage.set_phase(pi)
    second = stage.grab().toImage()
    assert not first.isNull() and first != second
    assert first.copy(620, 0, 300, 160) == second.copy(620, 0, 300, 160)
    assert stage._background.cacheKey() == cached and stage.geometry() == before
    stage.hide()
    backdrop._phase = 0.
    initial = backdrop.grab().toImage()
    backdrop._phase = pi
    later = backdrop.grab().toImage()
    assert initial != later
    assert initial.copy(0, 150, 900, 400) == later.copy(0, 150, 900, 400)


def test_clock_stops_when_hidden_inactive_minimized_or_motion_is_disabled(surface, monkeypatch):
    app, window, backdrop, stage = surface
    assert backdrop._clock.isActive()
    app.sendEvent(window, QEvent(QEvent.Type.WindowDeactivate))
    assert not backdrop._clock.isActive()
    app.sendEvent(window, QEvent(QEvent.Type.WindowActivate))
    assert backdrop._clock.isActive()
    monkeypatch.setattr(window, 'isMinimized', lambda: True)
    backdrop._advance()
    assert not backdrop._clock.isActive()
    monkeypatch.setattr(window, 'isMinimized', lambda: False)
    for setting in ('reduce_motion', 'increase_contrast'):
        backdrop._sync_motion()
        assert backdrop._clock.isActive()
        with monkeypatch.context() as patch:
            patch.setattr(background.preferences, setting, lambda: True)
            backdrop._advance()
            assert not backdrop._clock.isActive()
            if setting == 'increase_contrast':
                img = backdrop.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
                assert img.pixel(30, 30) == img.pixel(30, 220)
    backdrop._sync_motion()
    assert backdrop._clock.isActive()
    window.hide()
    assert not backdrop._clock.isActive()


def test_appearance_switch_persists_and_rolls_back_if_config_cannot_save(surface, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from one_dragon.base.config.custom_config import CustomConfig
    from zzz_od.gui.view.setting.remielle_appearance_interface import (
        RemielleAppearanceInterface,
    )

    app, window, backdrop, _ = surface
    window.background = backdrop
    monkeypatch.setattr('one_dragon.utils.os_utils.get_path_under_work_dir', lambda *parts: str(tmp_path))
    (tmp_path / 'custom.yml').write_text('theme: Light\n', encoding='utf-8')
    config = CustomConfig()
    page = RemielleAppearanceInterface(SimpleNamespace(custom_config=config), window)
    page.on_interface_shown()
    switch = page.gradient_opt.btn
    assert switch.isChecked() and backdrop._clock.isActive()
    switch.setChecked(False)
    assert not backdrop._clock.isActive() and not CustomConfig().dynamic_gradient
    page.show_info_bar = Mock()
    with monkeypatch.context() as patch:
        patch.setattr(config, 'save', Mock(side_effect=OSError()))
        switch.setChecked(True)
    assert not switch.isChecked() and not config.dynamic_gradient and not backdrop._clock.isActive()
    page.show_info_bar.assert_called_once()
    switch.setChecked(True)
    assert backdrop._clock.isActive() and CustomConfig().dynamic_gradient
    app.processEvents()


def test_destroyed_widget_cancels_deferred_settings_read_and_write(surface):
    from unittest.mock import Mock

    from one_dragon_qt.widgets.combo_box import ComboBox

    app, window, _, _ = surface
    first = ComboBox(window)
    adapter = Mock()
    first.init_with_adapter(adapter)
    first.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    adapter.get_value.assert_not_called()

    second = ComboBox(window)
    apply = second._apply_adapter_value = Mock()
    second.init_with_adapter(None)
    second.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    apply.assert_not_called()
