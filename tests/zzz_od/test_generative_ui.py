"""生成界面的声明式边界、状态和本地计算，不调用 Qt 或网络。"""
import importlib
from copy import deepcopy

import pytest


def api():
    """缺失框架必须先以清楚的断言失败。"""
    assert importlib.util.find_spec('zzz_od.ai.generative_ui') is not None, '尚未实现生成式界面框架'
    return importlib.import_module('zzz_od.ai.generative_ui.tools')


def tabs(identity='roles'):
    return {'component_id': identity, 'type': 'tabs', 'title': '队伍分工', 'props': {
        'items': [{'id': 'stun', 'label': '击破', 'content': '创造输出窗口', 'accent': 'stun'},
                  {'id': 'support', 'label': '支援', 'content': '提供增益', 'accent': 'support'}]}}


def request(*components, layout='vertical'):
    return {'schema_version': 1, 'layout': layout, 'components': list(components or [tabs()])}


def test_ui_protocol_copies_input_and_advertises_all_registered_components():
    module = api()
    raw = request()
    parsed = module.parse_ui(raw)
    raw['components'][0]['props']['items'][0]['label'] = 'changed'
    assert parsed['components'][0]['props']['items'][0]['label'] == '击破'
    schema = module.UI_TOOL_DEFINITION['function']['parameters']
    assert schema['additionalProperties'] is False
    assert module.component_types() == {'tabs', 'chart', 'calculator', 'form', 'checklist', 'flowchart', 'timeline', 'comparison', 'dashboard'}


@pytest.mark.parametrize('patch', [
    {'schema_version': 2}, {'schema_version': True}, {'script': 'import os'}, {'layout': 'html'},
    {'components': []}, {'components': [tabs(str(i)) for i in range(7)]},
    {'components': [{**tabs(), 'type': 'browser'}]},
    {'components': [{**tabs(), 'props': {'items': [{'id': 'x', 'label': 'A', 'content': 'B', 'action': 'start_task'}]}}]},
    {'components': [{**tabs(), 'props': {'items': [{'id': 'x', 'label': 'A', 'content': 'B'}] * 2}}]},
])
def test_unknown_unbounded_or_executable_fields_are_rejected(patch):
    module = api()
    with pytest.raises(ValueError):
        module.parse_ui({**request(), **patch})


def test_response_state_is_atomic_idempotent_and_keeps_generation_order():
    module = api()
    manager = module.UIStateManager('a' * 32)
    manager.append_text('先看队伍。')
    manager.add(request())
    manager.update('roles', {'selected': 'support'})
    manager.append_text('再看结论。')
    before = manager.document()
    manager.add(request())
    assert manager.document() == before
    assert [block['kind'] for block in before['blocks']] == ['text', 'components', 'text']
    assert before['states']['roles']['selected'] == 'support'
    with pytest.raises(ValueError):
        manager.add(request(tabs('new'), {**tabs(), 'title': '同编号不同内容'}))
    assert manager.document() == before
    with pytest.raises(ValueError):
        manager.update('roles', {'selected': 'unknown'})
    with pytest.raises(ValueError):
        manager.update('roles', {'selected': 'stun', 'action': 'start_task'})
    assert manager.document() == before


@pytest.mark.parametrize(('template', 'values', 'expected'), [
    ('energy_recovery', {'current': 180, 'maximum': 240, 'minutes_per_point': 6}, 360),
    ('pull_budget', {'currency': 1600, 'cost_per_pull': 160, 'tickets': 2}, 12),
    ('resource_cost', {'owned': 3, 'required': 20, 'per_run': 6, 'cost_per_run': 20}, 60),
    ('time_budget', {'tasks': 3, 'minutes_each': 5, 'break_minutes': 2}, 19),
])
def test_calculators_use_fixed_templates_and_explain_units(template, values, expected):
    module = api()
    result = module.calculate(template, values)
    assert result['value'] == expected
    assert result['formula'] and result['unit'] and result['assumptions']
    with pytest.raises(ValueError):
        module.calculate(template, {**values, 'script': 'eval(x)'})


@pytest.mark.parametrize('value', [float('inf'), float('nan'), True, -1, 10**20])
def test_non_finite_bool_and_out_of_range_calculator_inputs_fail(value):
    module = api()
    with pytest.raises(ValueError):
        module.calculate('energy_recovery', {'current': value, 'maximum': 240, 'minutes_per_point': 6})


def test_form_requires_explicit_answer_and_validates_choices_and_dates():
    module = api()
    form = {'component_id': 'plan', 'type': 'form', 'title': '今天怎么安排', 'props': {
        'mode': 'agent', 'fields': [
            {'id': 'goal', 'type': 'single', 'label': '目标', 'required': True,
             'options': [{'id': 'level', 'label': '升级'}, {'id': 'gear', 'label': '刷装备'}]},
            {'id': 'date', 'type': 'date', 'label': '日期', 'required': True}]}}
    manager = module.UIStateManager('b' * 32)
    manager.add(request(form))
    assert manager.document()['states']['plan']['values'] == {}
    with pytest.raises(ValueError):
        module.validate_form_values(form, {})
    with pytest.raises(ValueError):
        module.validate_form_values(form, {'goal': 'other', 'date': '2026-12-05'})
    with pytest.raises(ValueError):
        module.validate_form_values(form, {'goal': 'level', 'date': '2026-02-31'})
    assert module.validate_form_values(form, {'goal': 'level', 'date': '2026-12-05'})['goal'] == 'level'


def test_tool_datasets_are_whitelisted_bound_and_never_invent_missing_values():
    module = api()
    catalog = module.DataCatalog()
    descriptors = catalog.record('get_miyoushe_notes', {
        'ok': True, 'energy': {'current': 123, 'maximum': 240},
        'observed_at': '2026-12-05T22:00:00+08:00', 'token': 'must-not-escape'})
    assert descriptors
    dashboard = {'component_id': 'account', 'type': 'dashboard', 'title': '账号状态',
                 'props': {'dataset': descriptors[0]['id']}}
    parsed = module.parse_ui(request(dashboard), catalog)
    props = parsed['components'][0]['props']
    assert any(metric['value'] == 123 for metric in props['metrics'])
    assert 'must-not-escape' not in str(parsed)
    assert 'token' not in str(parsed)
    assert parsed['components'][0]['source']['kind'] == 'tool'
    with pytest.raises(ValueError):
        module.parse_ui(request({**dashboard, 'props': {'dataset': 'another-account'}}), catalog)
    assert not catalog.record('unknown_tool', {'ok': True, 'password': 'secret'})


def test_damaged_component_or_future_version_only_falls_back_locally():
    module = api()
    manager = module.UIStateManager('a' * 32)
    manager.add(request())
    raw = manager.document()
    damaged = deepcopy(raw)
    damaged['components'][0]['type'] = 'execute_code'
    restored = module.restore_document(damaged)
    assert restored['components'] == []
    assert restored['fallbacks']
    future = module.restore_document({**raw, 'schema_version': 99})
    assert future['fallbacks']
    assert raw['components'][0]['type'] == 'tabs'


@pytest.mark.parametrize('bad', [[], {}, True, 123])
def test_invalid_local_selection_is_a_validation_error(bad):
    module = api()
    manager = module.UIStateManager('a' * 32)
    manager.add(request())
    with pytest.raises(ValueError):
        manager.update('roles', {'selected': bad})


def test_hostile_history_layout_and_huge_numbers_safely_fall_back():
    module = api()
    manager = module.UIStateManager('a' * 32)
    manager.add(request())
    raw = manager.document()
    raw['blocks'][0]['layout'] = []
    assert module.restore_document(raw)['fallbacks']
    from zzz_od.ai.generative_ui.validator import bounded
    with pytest.raises(ValueError):
        bounded({'value': 10**1000})


def test_note_dataset_uses_real_engagement_and_weekly_fields():
    module = api()
    catalog = module.DataCatalog()
    descriptor = catalog.record('get_miyoushe_notes', {'ok': True,
        'energy': {'current': 200, 'maximum': 240}, 'engagement': {'current': 400, 'maximum': 400},
        'weekly_task': {'current': 3, 'maximum': 5}})[0]
    props, _ = catalog.resolve(descriptor['id'], 'dashboard')
    values = {metric['id']: metric['value'] for metric in props['metrics']}
    assert values['activity'] == 400
    assert values['weekly_task'] == 3


def test_form_editing_keeps_incomplete_time_draft_but_submit_rejects_it():
    module = api()
    form = {'component_id': 'time', 'type': 'form', 'title': '时间', 'props': {'mode': 'agent', 'fields': [
        {'id': 'time', 'type': 'time', 'label': '时间', 'required': True}]}}
    from zzz_od.ai.generative_ui.state import validate_state
    assert validate_state(form, {'values': {'time': '20:'}, 'status': 'editing'})['values']['time'] == '20:'
    with pytest.raises(ValueError):
        module.validate_form_values(form, {'time': '20:'})


def test_web_sources_require_an_actual_source_id_from_this_turn():
    module = api()
    catalog = module.DataCatalog()
    assert hasattr(catalog, 'record_web_sources'), '公开资料组件需要复用已验证的联网来源'
    catalog.record_web_sources([{'id': 'web1', 'url': 'https://example.com/notice', 'title': '官方公告',
        'published_at': None, 'retrieved_at': '2026-12-05T22:00:00+08:00'}])
    data = tabs()
    data['source'] = {'kind': 'web', 'label': '模型提供的标题', 'scope': '概括已读网页', 'ref': 'web1'}
    parsed = module.parse_ui(request(data), catalog)
    assert parsed['components'][0]['source']['label'] == '官方公告'
    data['source']['ref'] = 'web999'
    with pytest.raises(ValueError):
        module.parse_ui(request(data), catalog)


@pytest.mark.parametrize(('tool', 'result', 'origin'), [
    ('list_tasks', {'ok': True, 'items': [{'id': 'coffee', 'name': '咖啡', 'record_status': 1},
        {'id': 'unknown', 'name': '未知状态任务', 'record_status': None}], 'total': 2}, 'program'),
    ('get_miyoushe_notes', {'ok': True, 'energy': {'current': 100, 'maximum': 240},
        'scratch_card': 'done', 'engagement': {'current': 400, 'maximum': 400}}, 'game'),
])
def test_readonly_checklists_bind_actual_tool_data_and_cannot_be_manually_changed(tool, result, origin):
    module = api()
    catalog = module.DataCatalog()
    descriptors = catalog.record(tool, result)
    reference = next(item['id'] for item in descriptors if 'checklist' in item['supports'])
    raw = {'component_id': 'status', 'type': 'checklist', 'title': '真实状态', 'props': {'dataset': reference}}
    manager = module.UIStateManager('a' * 32)
    manager.add(request(raw), catalog)
    saved = manager.document()
    assert saved['components'][0]['props']['origin'] == origin
    assert saved['components'][0]['props']['items'][0]['done'] is True
    with pytest.raises(ValueError):
        manager.update('status', {'checked': []})
    if origin == 'program':
        unknown = next(item for item in saved['components'][0]['props']['items'] if item['label'] == '未知状态任务')
        assert unknown['done'] is None, '没有记录的任务必须保留为未知，不能当成未完成或过滤掉'
