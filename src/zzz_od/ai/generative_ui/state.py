"""组件本地状态与表单数据的受控协议，不包含 UI 或任务执行。"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, time
from typing import Any

from zzz_od.ai.generative_ui.calculators import calculate
from zzz_od.ai.generative_ui.schema import number
from zzz_od.ai.generative_ui.validator import bounded, validate


def validate_form_values(component: dict[str, Any], values: Any, *, partial: bool = False) -> dict[str, Any]:
    """输入永远不作为工具授权；必填只在用户明确提交时检查。"""
    fields = {field['id']: field for field in component['props']['fields']}
    bounded(values, 12_000)
    if not isinstance(values, dict) or set(values) - set(fields):
        raise ValueError('表单包含未知字段')
    for identity, field in fields.items():
        value = values.get(identity)
        if value is None or value == '' or value == []:
            if field['required'] and not partial:
                raise ValueError(f'请填写「{field["label"]}」')
            continue
        kind = field['type']
        if kind in {'number', 'slider'}:
            validate(value, number(field['minimum'], field['maximum']), field['label'])
        elif kind in {'select', 'single', 'multi'}:
            selected = value if kind == 'multi' else [value]
            allowed = {option['id'] for option in field['options']}
            if not isinstance(selected, list) or len(selected) > len(allowed) or any(
                    not isinstance(item, str) or item not in allowed for item in selected) or len(set(selected)) != len(selected):
                raise ValueError('请选择表单提供的有效选项')
        elif not isinstance(value, str) or len(value) > 1000:
            raise ValueError('表单文字过长或格式无效')
        elif kind == 'date':
            if partial:
                continue
            try:
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError()
            except ValueError:
                raise ValueError('请输入有效日期 YYYY-MM-DD') from None
        elif kind == 'time':
            if partial:
                continue
            try:
                if len(value) != 5:
                    raise ValueError()
                time.fromisoformat(value)
            except ValueError:
                raise ValueError('请输入有效时间 HH:MM') from None
    return deepcopy(values)


def initial_state(component: dict[str, Any]) -> dict[str, Any]:
    kind, props = component['type'], component['props']
    if kind == 'tabs':
        return {'selected': props.get('default_id', props['items'][0]['id'])}
    if kind == 'calculator':
        return {'values': deepcopy(props['values']), 'unit': 'default'}
    if kind == 'form':
        return {'values': {}, 'status': 'editing'}
    if kind == 'checklist':
        return {'checked': [item['id'] for item in props['items'] if item['done']]}
    if kind == 'flowchart':
        return {'selected': props.get('current', props['nodes'][0]['id'])}
    if kind == 'timeline':
        return {'selected': props['events'][0]['id']}
    return {}


def validate_state(component: dict[str, Any], state: Any) -> dict[str, Any]:
    """返回完整状态快照；字段严格白名单，不能携带动作或路径。"""
    bounded(state, 16_000)
    if not isinstance(state, dict):
        raise ValueError('组件状态格式无效')
    kind, props = component['type'], component['props']
    allowed = {'tabs': {'selected'}, 'chart': {'selected'}, 'calculator': {'values', 'unit'},
               'form': {'values', 'status'}, 'checklist': {'checked'}, 'flowchart': {'selected'},
               'timeline': {'selected'}, 'comparison': {'selected'}, 'dashboard': {'selected'}}[kind]
    allowed = allowed | {'collapsed'}
    if set(state) - allowed or 'collapsed' in state and type(state['collapsed']) is not bool:
        raise ValueError('组件状态包含未知字段')
    result = {**initial_state(component), **deepcopy(state)}
    if kind in {'tabs', 'flowchart', 'timeline'}:
        key = {'tabs': 'items', 'flowchart': 'nodes', 'timeline': 'events'}[kind]
        if not isinstance(result['selected'], str) or result['selected'] not in {item['id'] for item in props[key]}:
            raise ValueError('所选组件条目不存在')
    elif kind in {'chart', 'dashboard'} and 'selected' in result:
        chart = props if kind == 'chart' else props.get('chart')
        selected = result['selected']
        if (not chart or not isinstance(selected, list) or len(selected) != 2
                or any(type(index) is not int for index in selected)
                or not 0 <= selected[0] < len(chart['series']) or not 0 <= selected[1] < len(chart['labels'])):
            raise ValueError('所选图表数据点无效')
    elif kind == 'comparison' and 'selected' in result and (not isinstance(result['selected'], str) or result['selected'] not in {item['id'] for item in props['objects']}):
        raise ValueError('所选对比对象不存在')
    elif kind == 'calculator':
        calculate(props['template'], result['values'], result['unit'])
    elif kind == 'form':
        if not isinstance(result['status'], str) or result['status'] not in {'editing', 'submitted', 'cancelled', 'expired'}:
            raise ValueError('表单状态无效')
        validate_form_values(component, result['values'], partial=result['status'] != 'submitted')
    elif kind == 'checklist':
        checked = result['checked']
        if (not isinstance(checked, list) or len(checked) > len(props['items']) or any(
                not isinstance(identity, str) or identity not in {item['id'] for item in props['items']} for identity in checked)
                or len(set(checked)) != len(checked)):
            raise ValueError('清单选中项无效')
        if props['origin'] != 'planning' and checked != initial_state(component)['checked']:
            raise ValueError('程序和游戏状态清单只读，不能手动修改真实记录')
    return result
