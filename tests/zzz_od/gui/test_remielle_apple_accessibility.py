"""颜色、键盘与系统动画偏好的可使用性回归。"""

import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QAbstractAnimation, Qt
from PySide6.QtGui import QMovie
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, FluentIcon, SettingCard

from zzz_od.gui.widgets.remielle_mascot import RemielleMascot
from zzz_od.gui.widgets.remielle_navigation import RemielleNavigationInterface
from zzz_od.gui.widgets.remielle_theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    apply_control_skin,
    apply_settings_skin,
)


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def contrast(first: str, second: str) -> float:
    def luminance(color: str) -> float:
        rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
        return sum(value * weight for value, weight in zip(linear, (.2126, .7152, .0722), strict=True))

    a, b = sorted((luminance(first), luminance(second)))
    return (b + .05) / (a + .05)


@pytest.mark.parametrize('palette', [LIGHT_PALETTE, DARK_PALETTE])
def test_text_and_primary_action_contrast_in_both_appearances(palette):
    for surface in (palette.canvas, palette.panel_top, palette.hero_top, palette.hero_bottom):
        for foreground in (palette.text, palette.muted, palette.violet):
            assert contrast(foreground, surface) >= 4.5, (foreground, surface)
    assert contrast(palette.on_accent, palette.violet) >= 4.5


def test_product_text_meets_desktop_sizes_without_changing_global_font(app):
    previous = app.font()
    root = QWidget()
    body = BodyLabel('正文', root)
    caption = CaptionLabel('说明', root)
    apply_control_skin(root)
    assert body.font().pointSizeF() >= 13
    assert caption.font().pointSizeF() >= 10.5
    assert app.font() == previous
    root.close()


def test_settings_labels_keep_readable_text_and_room_for_both_lines(app):
    root = QWidget()
    layout = QHBoxLayout(root)
    card = SettingCard(FluentIcon.SETTING, '设置名称', '设置说明', root)
    layout.addWidget(card)
    apply_settings_skin(root)
    root.show()
    app.processEvents()
    assert card.titleLabel.font().pointSizeF() >= 13
    assert card.contentLabel.font().pointSizeF() >= 10.5
    assert card.titleLabel.geometry().bottom() < card.contentLabel.geometry().top()
    root.close()


def test_sidebar_restores_search_and_keyboard_route_activation(app):
    window = QWidget()
    window.resize(1000, 740)
    window.titleBar = QWidget(window)
    window.titleBar.hBoxLayout = QHBoxLayout(window.titleBar)
    ctx = SimpleNamespace(one_dragon_config=SimpleNamespace(current_active_instance=None))
    nav = RemielleNavigationInterface(ctx, window)
    layout = QHBoxLayout(window)
    layout.addWidget(nav)
    layout.addWidget(QWidget(window), 1)
    nav.attach_titlebar(window.titleBar)
    selected = Mock()
    item = nav.addItem('tasks', FluentIcon.CHECKBOX, '任务', selected)
    window.show()
    app.processEvents()
    nav.toggle_sidebar()
    app.processEvents()
    assert nav.isHidden()
    assert nav.menu_button.isVisible()
    nav.show_and_focus_search()
    app.processEvents()
    assert not nav.isHidden()
    assert nav.header.search.hasFocus()
    item.setFocus()
    QTest.keyClick(item, Qt.Key.Key_Return)
    assert selected.call_count == 1
    window.close()


def test_reduced_motion_preserves_keyboard_pose_switching(app, monkeypatch):
    from one_dragon.utils.os_utils import get_resource_path
    from zzz_od.gui.widgets import remielle_mascot

    monkeypatch.setattr(remielle_mascot, 'reduce_motion', lambda: True, raising=False)
    mascot = RemielleMascot(asset_dir=get_resource_path('assets', 'ui', 'remielle', 'official'))
    mascot.show()
    app.processEvents()
    assert mascot.pose_count == 6
    assert mascot._movie.state() != QMovie.MovieState.Running
    mascot.setFocus()
    for _ in range(3):
        QTest.keyClick(mascot, Qt.Key.Key_Space)
    assert mascot.current_pose() == 1
    assert mascot.animation.state() == QAbstractAnimation.State.Stopped
    assert mascot._squash == 0
    assert mascot._movie.state() != QMovie.MovieState.Running
    mascot.close()
