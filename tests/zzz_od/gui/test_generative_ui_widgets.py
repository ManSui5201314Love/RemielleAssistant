"""原生组件的真实点击、计算、窄窗、历史状态与增量渲染。"""
import importlib
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget
from qfluentwidgets import Theme, setTheme

from zzz_od.ai.generative_ui.tools import UIStateManager


def renderer():
    assert importlib.util.find_spec('zzz_od.gui.generative_ui') is not None, '尚未实现原生组件渲染器'
    return importlib.import_module('zzz_od.gui.generative_ui.renderer')


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def component(kind, props, identity=None):
    return {'component_id': identity or kind, 'type': kind, 'title': '原生交互测试', 'props': props}


def tab():
    return component('tabs', {'items': [{'id': 'a', 'label': '击破', 'content': '创造输出窗口', 'accent': 'stun'},
        {'id': 'b', 'label': '支援', 'content': '提供增益', 'accent': 'support'},
        {'id': 'c', 'label': '输出', 'content': '集中输出', 'accent': 'attack'}]})


def test_native_tabs_wrap_and_change_only_local_state(app):
    module = renderer()
    root = QWidget()
    root.resize(380, 600)
    root.show()
    panel = module.create_component(tab(), {}, root)
    panel.resize(330, 430)
    panel.show()
    changes = []
    panel.state_changed.connect(lambda identity, state: changes.append((identity, state)))
    QTest.qWait(30)
    panel.buttons[1].click()
    assert panel.state['selected'] == 'b'
    assert panel.detail.text() == '提供增益'
    assert changes[-1] == ('tabs', {'selected': 'b'})
    assert any(button.y() > panel.buttons[0].y() for button in panel.buttons[1:])
    QTest.keyClick(panel.buttons[2], Qt.Key.Key_Space)
    assert panel.state['selected'] == 'c'
    root.close()


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_calculator_local_controls_update_formula_without_provider(app, theme):
    module = renderer()
    setTheme(theme)
    root = QWidget()
    panel = module.create_component(component('calculator', {'template': 'pull_budget',
        'values': {'currency': 1600, 'cost_per_pull': 160, 'tickets': 2}}), {}, root)
    panel.resize(500, 500)
    panel.show()
    assert '12' in panel.result.text()
    panel.inputs['currency'].setValue(3200)
    assert panel.state['values']['currency'] == 3200
    assert '22' in panel.result.text()
    assert '菲林' in panel.formula.text()
    root.close()


def test_form_has_no_default_agent_answer_and_history_cannot_resubmit(app):
    module = renderer()
    data = component('form', {'mode': 'agent', 'fields': [{'id': 'goal', 'type': 'select', 'label': '目标',
        'required': True, 'options': [{'id': 'daily', 'label': '每日'}, {'id': 'level', 'label': '养成'}]}]})
    root = QWidget()
    panel = module.create_component(data, {}, root)
    assert panel.state['values'] == {}
    assert not panel.submit_button.isEnabled()
    panel.set_active_form('request-id')
    submitted = []
    panel.form_submitted.connect(lambda *args: submitted.append(args))
    panel.inputs['goal'].setCurrentIndex(2)
    panel.submit_button.click()
    assert submitted == [('request-id', {'goal': 'level'}, False)]
    panel.set_active_form(None)
    panel.submit_button.click()
    assert len(submitted) == 1
    root.close()


def test_incremental_render_reuses_components_and_keeps_local_selection(app):
    module = renderer()
    manager = UIStateManager('a' * 32)
    manager.append_text('先看这里。')
    manager.add({'schema_version': 1, 'layout': 'columns', 'components': [tab(), component('calculator',
        {'template': 'energy_recovery', 'values': {'current': 180, 'maximum': 240, 'minutes_per_point': 6}})]})
    root = module.UIContent()
    root.resize(750, 1000)
    root.set_document(manager.document())
    panel = root.cards['tabs']
    panel.buttons[1].click()
    manager.update('tabs', {'selected': 'b'})
    manager.append_text('后面的解释正在继续。')
    root.set_document(manager.document())
    assert root.cards['tabs'] is panel
    assert panel.state['selected'] == 'b'
    assert len(root.texts) == 2
    for theme in (Theme.LIGHT, Theme.DARK):
        setTheme(theme)
        root.apply_theme()
        assert root.cards['tabs'] is panel
        assert panel.state['selected'] == 'b'
    root.close()


@pytest.mark.parametrize(('kind', 'props'), [
    ('chart', {'kind': 'line', 'labels': ['周一', '周二'], 'series': [{'name': '数量', 'values': [10, None]}], 'unit': '个', 'scope': '示例两天'}),
    ('checklist', {'origin': 'planning', 'items': [{'id': 'a', 'label': '先喝咖啡', 'done': False}]}),
    ('flowchart', {'direction': 'horizontal', 'nodes': [{'id': 'a', 'label': '检查', 'content': '只讲解'},
        {'id': 'b', 'label': '运行', 'content': '点击不执行'}], 'edges': [{'from': 'a', 'to': 'b', 'label': '配置齐全'}]}),
    ('timeline', {'events': [{'id': 'a', 'time': '今晚', 'title': '计划', 'content': '手动安排', 'status': 'planned'}]}),
    ('comparison', {'objects': [{'id': 'a', 'label': '方案甲'}, {'id': 'b', 'label': '方案乙'}],
        'rows': [{'label': '消耗', 'values': [10, None]}]}),
    ('dashboard', {'metrics': [{'id': 'a', 'label': '资源', 'value': None, 'unit': '个'}]}),
])
def test_every_component_is_native_and_resizes_without_network(app, kind, props):
    module = renderer()
    root = QWidget()
    data = component(kind, props)
    data['source'] = {'kind': 'example', 'label': '离线测试', 'scope': '仅测试布局'}
    panel = module.create_component(data, {}, root)
    for width in (320, 680):
        panel.resize(width, 650)
        panel.show()
        QTest.qWait(10)
        assert not panel.grab().isNull()
    if kind == 'comparison':
        assert panel.table.item(0, 2).text() == '未知'
    root.close()


def test_late_component_event_cannot_change_replaced_response(app):
    module = renderer()
    def snapshot(response):
        manager = UIStateManager(response * 32)
        manager.add({'schema_version': 1, 'layout': 'vertical', 'components': [tab()]})
        return manager.document()
    root = module.UIContent()
    root.set_document(snapshot('a'))
    old = root.cards['tabs']
    changes = []
    root.state_changed.connect(lambda *args: changes.append(args))
    root.set_document(snapshot('b'))
    old.state_changed.emit('tabs', {'selected': 'b'})
    assert changes == [], '迟到的旧组件事件不能套用新回复身份'
    root.close()


@pytest.mark.parametrize('bad', ['corrupt', [1, 2, 3]])
def test_broken_ui_still_allows_reading_and_copying_chat_text(app, bad):
    from zzz_od.gui.widgets.chat_message import ChatTranscript
    root = ChatTranscript()
    root.set_messages([{'role': 'assistant', 'content': '原正文必须保留', 'ui': bad}], identity='1:history')
    assert '原正文必须保留' in root.toPlainText()
    root.items[0].copy_button.click()
    assert QApplication.clipboard().text() == '原正文必须保留'
    root.close()


def test_component_collapse_roundtrips_without_losing_selection(app):
    module = renderer()
    root = QWidget()
    panel = module.create_component(tab(), {'selected': 'b'}, root)
    assert hasattr(panel, 'collapse_button'), '组件需要可恢复的折叠入口'
    panel.collapse_button.click()
    assert panel.state['collapsed'] is True
    panel.set_state({'selected': 'b', 'collapsed': False})
    assert panel.detail.text() == '提供增益'
    assert not panel.content.isHidden()
    root.close()


def test_local_interaction_at_bottom_keeps_reading_position(app):
    from zzz_od.gui.widgets.chat_message import ChatTranscript
    manager = UIStateManager('a' * 32)
    data = tab()
    data['props']['items'][1]['content'] = '更长的说明。' * 100
    manager.append_text('开头\n\n' * 30)
    manager.add({'schema_version': 1, 'layout': 'vertical', 'components': [data]})
    message = {'role': 'assistant', 'content': '', 'ui': manager.document()}
    root = ChatTranscript()
    root.resize(680, 500)
    root.show()
    root.set_messages([message], identity='1:history')
    QTest.qWait(50)
    bar = root.verticalScrollBar()
    original = bar.value()
    assert original == bar.maximum() and original > 0
    def update(identity, key, value):
        manager.update(key, value)
        root.set_messages([{**message, 'ui': manager.document()}], identity='1:history')
    root.ui_state_changed.connect(update)
    root.items[0].ui_content.cards['tabs'].buttons[1].click()
    QTest.qWait(50)
    assert abs(bar.value() - original) <= 2, '本地切换不能把阅读位置推到新底部'
    root.close()


def test_local_state_does_not_rewrite_any_markdown_document(app):
    from zzz_od.gui.widgets.chat_message import ChatMessage
    manager = UIStateManager('a' * 32)
    manager.append_text('组件前面的正文。')
    manager.add({'schema_version': 1, 'layout': 'vertical', 'components': [tab()]})
    message = ChatMessage('assistant')
    message.set_message({'content': '还在继续的正文。', 'state': 'streaming', 'ui': manager.document()})
    changed = []
    message.body.document().contentsChanged.connect(lambda: changed.append('body'))
    message.ui_content.texts[0].document().contentsChanged.connect(lambda: changed.append('before'))
    manager.update('tabs', {'selected': 'b'})
    message.set_message({'content': '还在继续的正文。', 'state': 'streaming', 'ui': manager.document()})
    assert changed == [], '本地状态不能重新设置整段 Markdown'
    message.close()


def test_calculator_preserves_smallest_allowed_value_and_slider_minimum(app):
    module = renderer()
    panel = module.create_component(component('calculator', {'template': 'resource_cost',
        'values': {'owned': 0, 'required': 1, 'per_run': 0.001, 'cost_per_run': 1}}), {})
    assert panel.inputs['per_run'].value() == 0.001
    panel.inputs['per_run'].setValue(1)
    panel.sliders['per_run'].setValue(0)
    assert panel.inputs['per_run'].value() == 0.001
    assert panel.state['values']['per_run'] == 0.001
    panel.close()


def test_form_slider_can_reach_whole_range_and_displays_value(app):
    module = renderer()
    panel = module.create_component(component('form', {'mode': 'local', 'fields': [
        {'id': 'budget', 'type': 'slider', 'label': '预算', 'required': True, 'minimum': 0,
         'maximum': 1_000_000, 'step': 1}]}), {})
    control = panel.inputs['budget']
    assert hasattr(control, 'spin'), '滑块输入需要显示并可精确输入当前数值'
    control.slider.setValue(control.slider.maximum())
    assert panel.state['values']['budget'] == 1_000_000
    assert control.spin.value() == 1_000_000
    panel.close()


@pytest.mark.parametrize('kind', ['bar', 'line', 'pie', 'donut', 'hbar'])
def test_chart_shapes_support_keyboard_data_selection_and_matching_legend(app, kind):
    module = renderer()
    data = component('chart', {'kind': kind, 'labels': ['甲', '乙'],
        'series': [{'name': '数量', 'values': [10, 20], 'accent': 'resource'}], 'unit': '点', 'scope': '两点示例'})
    data['source'] = {'kind': 'example', 'label': '测试', 'scope': '非真实账号'}
    panel = module.create_component(data, {})
    panel.resize(480, 550)
    panel.show()
    QTest.qWait(15)
    QTest.keyClick(panel.canvas, Qt.Key.Key_Right)
    assert panel.state['selected'] == [0, 1]
    assert '20' in panel.selection_label.text()
    labels = [label for label in panel.findChildren(QLabel) if label.property('legendLabel')]
    assert panel.canvas.color(0, 0).name() in labels[0].styleSheet()
    panel.close()


def test_tall_component_keeps_content_together_instead_of_spreading_labels(app):
    panel = renderer().create_component(tab(), {})
    panel.resize(600, 900)
    panel.show()
    QTest.qWait(20)
    assert panel.detail.y() - panel.grid.geometry().bottom() <= 24
    assert panel.detail.height() <= 80, '短说明不应被拉成占满高度的文字块'
    panel.close()


def test_reduce_motion_disables_selection_transition(app, monkeypatch):
    theme = importlib.import_module('zzz_od.gui.generative_ui.theme')
    from PySide6.QtCore import QAbstractAnimation
    monkeypatch.setattr(theme, 'reduce_motion', lambda: True)
    parent = QWidget()
    parent.show()
    button = theme.SemanticButton('击破', parent, 'stun')
    button.show()
    button.setChecked(True)
    assert button._transition.state() == QAbstractAnimation.State.Stopped
    assert button.isChecked()
    parent.close()


def test_existing_semantic_button_tracks_theme_without_replacing_selection(app):
    from PySide6.QtGui import QPalette
    from qfluentwidgets import qconfig

    from zzz_od.gui.generative_ui.theme import SemanticButton
    from zzz_od.gui.widgets.remielle_theme import skin_palette

    original = qconfig.themeMode.value
    parent = QWidget()
    try:
        setTheme(Theme.LIGHT, save=False)
        button = SemanticButton('只看待处理', parent, 'warning')
        button.setChecked(True)
        parent.show()
        for target in (Theme.DARK, Theme.LIGHT):
            setTheme(target, save=False)
            button.apply_theme()
            app.processEvents()
            assert button.caption.palette().color(QPalette.ColorRole.WindowText).name() == skin_palette().text
            assert button.isChecked()
    finally:
        parent.close()
        setTheme(original, save=False)


def test_readonly_unknown_checklist_is_visibly_unknown_and_not_unchecked(app):
    data = component('checklist', {'origin': 'program', 'items': [
        {'id': 'unknown', 'label': '待核实状态', 'done': None}]})
    data['source'] = {'kind': 'tool', 'label': '本地快照', 'scope': '本页', 'ref': 'data_1'}
    panel = renderer().create_component(data, {})
    assert panel.boxes['unknown'].checkState() == Qt.CheckState.PartiallyChecked
    assert not panel.boxes['unknown'].isEnabled()
    assert '未知' in panel.count.text()
    panel.close()


def test_long_chinese_checklist_label_wraps_in_pet_width(app):
    data = component('checklist', {'origin': 'planning', 'items': [
        {'id': 'long', 'label': '请先确认当前账号和任务设置。' * 10, 'done': False}]})
    panel = renderer().create_component(data, {})
    panel.resize(320, 600)
    panel.show()
    QTest.qWait(20)
    assert panel.boxes['long'].minimumSizeHint().width() <= 320
    panel.close()


@pytest.mark.parametrize('theme', [Theme.LIGHT, Theme.DARK])
def test_semantic_button_text_keeps_contrast_in_all_selection_states(app, theme):
    from PySide6.QtGui import QColor

    module = importlib.import_module('zzz_od.gui.generative_ui.theme')
    from zzz_od.gui.widgets.remielle_theme import skin_palette
    setTheme(theme)
    palette = skin_palette()
    foreground, canvas = QColor(palette.text), QColor(palette.canvas)
    def luminance(channels):
        linear = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4 for value in channels]
        return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]
    text_luma = luminance([foreground.redF(), foreground.greenF(), foreground.blueF()])
    for tone in module.SEMANTIC_COLORS:
        accent = module.semantic_color(tone)
        for alpha in range(16, 56):
            blend = [(a * alpha + b * (255 - alpha)) / 255 for a, b in zip(
                [accent.redF(), accent.greenF(), accent.blueF()], [canvas.redF(), canvas.greenF(), canvas.blueF()], strict=True)]
            background_luma = luminance(blend)
            ratio = (max(text_luma, background_luma) + .05) / (min(text_luma, background_luma) + .05)
            assert ratio >= 4.5, (theme, tone, alpha, ratio)


def test_future_ui_version_retains_legacy_tool_commentary(app):
    from zzz_od.gui.widgets.chat_message import ChatMessage
    message = ChatMessage('assistant')
    message.set_message({'content': '最后的正文', 'ui': {'schema_version': 99}, 'tool_steps': [
        {'id': 'a', 'name': 'render_ui', 'title': '交互内容', 'state': 'complete', 'detail': '已展示',
         'commentary': '这段前言也需要回退保留'}]})
    assert '这段前言也需要回退保留' in message.tools._steps[0]['commentary']
    message.close()


def test_conditional_flow_labels_do_not_cover_any_node(app):
    from PySide6.QtCore import QPoint, QPointF, QRectF

    data = component('flowchart', {'direction': 'horizontal', 'nodes': [
        {'id': 'check', 'label': '检查配置', 'content': '先检查'},
        {'id': 'ready', 'label': '准备运行', 'content': '已配置'},
        {'id': 'settings', 'label': '前往配置', 'content': '缺配置'}],
        'edges': [{'from': 'check', 'to': 'ready', 'label': '配置齐全'},
                  {'from': 'check', 'to': 'settings', 'label': '缺少配置'}]})
    panel = renderer().create_component(data, {})
    panel.resize(620, 700)
    panel.show()
    QTest.qWait(30)
    panel.grab()
    assert hasattr(panel.canvas, 'connections'), '流程边需要独立的可悬停标签区域'
    assert len(panel.canvas.connections) == 2
    for connection in panel.canvas.connections:
        assert not connection.label_rect.isEmpty()
        for button in panel.buttons:
            box = QRectF(QPointF(button.mapTo(panel.canvas, QPoint(0, 0))), button.size())
            assert not connection.label_rect.intersects(box), '条件标签不能盖住节点文字'
    panel.close()


def test_calculator_hides_redundant_decimal_zeroes_without_losing_precision(app):
    data = component('calculator', {'template': 'energy_recovery',
        'values': {'current': 180, 'maximum': 240, 'minutes_per_point': 6}})
    panel = renderer().create_component(data, {})
    assert panel.inputs['current'].text() == '180'
    assert panel.inputs['minutes_per_point'].text() == '6'
    panel.close()
