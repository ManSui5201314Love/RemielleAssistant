"""页面在常用与窄窗口中的交互和几何约束。"""

import os
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtWidgets import QApplication, QBoxLayout, QScrollArea
from qfluentwidgets import (
    CheckBox,
    HyperlinkButton,
    Pivot,
    PrimaryPushButton,
    PushButton,
    SwitchButton,
    qconfig,
)

from zzz_od.gui.view.setting.remielle_appearance_interface import (
    RemielleAppearanceInterface,
)
from zzz_od.gui.widgets.chat_prompt_card import ChatPromptDeck
from zzz_od.gui.widgets.remielle_page import RemiellePageHeader
from zzz_od.gui.widgets.remielle_theme import apply_control_skin, apply_settings_skin


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_header_moves_actions_below_description_without_clipping(app):
    header = RemiellePageHeader('定时计划', '安排小助手的工作时间。', 'SCHEDULE')
    button = PushButton('新建计划', header)
    header.add_action(button)
    header.resize(480, 180)
    header.show()
    app.processEvents()
    assert header.row.direction() == QBoxLayout.Direction.TopToBottom
    assert button.geometry().top() >= header.description.geometry().bottom()
    assert header.rect().contains(button.geometry())
    header.resize(900, 100)
    app.processEvents()
    assert header.row.direction() == QBoxLayout.Direction.LeftToRight
    header.close()


def test_prompt_cards_keep_selection_and_reflow_on_narrow_width(app):
    deck = ChatPromptDeck()
    prompts = []
    deck.prompt_requested.connect(prompts.append)
    deck.resize(400, 250)
    deck.show()
    app.processEvents()
    assert len({button.y() for button in deck.buttons}) == 3
    assert all(deck.rect().contains(button.geometry()) for button in deck.buttons)
    deck.buttons[1].click()
    assert len(prompts) == 1 and '任务' in prompts[0]
    deck.resize(800, 112)
    app.processEvents()
    assert len({button.y() for button in deck.buttons}) == 1
    deck.close()


def test_appearance_password_controls_fit_and_retain_validation(app, monkeypatch):
    page = RemielleAppearanceInterface(Mock())
    page._init_layout()
    apply_settings_skin(page)
    page.resize(450, 700)
    page.show()
    app.processEvents()
    help_label = page.help_opt.contentLabel
    assert help_label.height() >= help_label.heightForWidth(help_label.width())
    for card in (page.theme_color_mode_opt, page.custom_banner_opt):
        label = card.contentLabel
        if label.isVisible():
            assert label.height() >= label.heightForWidth(label.width())
        assert card.password.mapTo(card, card.password.rect().topLeft()).y() > card.titleLabel.y()
        for control in (card.password, card.toggle_button, card.extra_btn, card.btn):
            bounds = control.rect().translated(control.mapTo(card, control.rect().topLeft()))
            assert card.rect().contains(bounds), (control, bounds, card.rect())
        rejected = Mock()
        monkeypatch.setattr(card, '_show_password_error_dialog', rejected)
        card.btn.setChecked(True)
        assert rejected.call_count == 1
        assert not card.btn.isChecked()
        card.toggle_button.click()
        assert card.password.echoMode() == card.password.EchoMode.Normal
    assert page.findChild(QScrollArea).horizontalScrollBar().maximum() == 0
    page.close()


def test_product_control_styles_preserve_settings_and_clicks(app):
    initial = qconfig.themeColor.value
    for control in (CheckBox(), SwitchButton(), PrimaryPushButton('开始'),
                    Pivot(), HyperlinkButton('https://example.com', '素材来源')):
        apply_control_skin(control)
        apply_control_skin(control)
        assert control.property('remielleControlSkin')
    assert qconfig.themeColor.value == initial
