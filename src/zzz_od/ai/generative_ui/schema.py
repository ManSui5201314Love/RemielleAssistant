"""组件注册表是工具参数与执行校验的同一事实来源。"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

Schema = dict[str, Any]
ACCENTS: tuple[str, ...] = ('auto', 'stun', 'support', 'attack', 'anomaly', 'defense', 'resource', 'time',
                          'success', 'warning', 'danger', 'info', 'neutral', 'purple', 'blue', 'amber', 'green', 'rose')


def text(limit: int = 1000, minimum: int = 1) -> Schema:
    return {'type': 'string', 'minLength': minimum, 'maxLength': limit}


def enum(*values: str) -> Schema:
    return {'type': 'string', 'enum': list(values)}


def obj(properties: Schema, required: tuple[str, ...] | None = None) -> Schema:
    return {'type': 'object', 'properties': properties,
            'required': list(properties if required is None else required), 'additionalProperties': False}


def array(items: Schema, maximum: int, minimum: int = 1) -> Schema:
    return {'type': 'array', 'items': items, 'minItems': minimum, 'maxItems': maximum}


def number(minimum: float = 0, maximum: float = 1_000_000) -> Schema:
    return {'type': 'number', 'minimum': minimum, 'maximum': maximum}


ID: Schema = {**text(48), 'pattern': '^[A-Za-z0-9_-]+$'}
ACCENT: Schema = enum(*ACCENTS)
NULLABLE_NUMBER: Schema = {'anyOf': [number(-1_000_000_000, 1_000_000_000), {'type': 'null'}]}
SOURCE: Schema = obj({'kind': enum('example', 'assumption', 'user', 'tool', 'web'), 'label': text(160),
                      'scope': text(200), 'updated_at': text(80, 0), 'ref': ID}, ('kind', 'label', 'scope'))
OPTION: Schema = obj({'id': ID, 'label': text(80)})
ITEM: Schema = obj({'id': ID, 'label': text(100), 'content': text(3000), 'accent': ACCENT}, ('id', 'label', 'content'))
METRIC: Schema = obj({'id': ID, 'label': text(100), 'value': NULLABLE_NUMBER, 'unit': text(30, 0),
                      'maximum': number(0.000001, 1_000_000_000), 'status': text(80, 0), 'accent': ACCENT},
                     ('id', 'label', 'value', 'unit'))
SERIES: Schema = obj({'name': text(80), 'values': array(NULLABLE_NUMBER, 120), 'accent': ACCENT}, ('name', 'values'))
CHART: Schema = obj({'kind': enum('bar', 'line', 'pie', 'donut', 'hbar'),
                    'labels': array(text(80), 120), 'series': array(SERIES, 6), 'unit': text(30, 0), 'scope': text(200)})
DATASET: Schema = obj({'dataset': ID})


def _fields() -> Schema:
    base = {'id': ID, 'label': text(100), 'required': {'type': 'boolean'}}
    variants: list[Schema] = []
    for kind in ('text', 'number', 'date', 'time', 'select', 'single', 'multi', 'slider'):
        properties = {**base, 'type': {'const': kind, 'type': 'string'}}
        if kind in {'select', 'single', 'multi'}:
            properties['options'] = array(OPTION, 12, 2)
        elif kind in {'number', 'slider'}:
            properties.update(minimum=number(-1_000_000), maximum=number(-1_000_000), step=number(0.001, 1_000_000))
        required = ('id', 'label', 'required', 'type') + (
            ('options',) if kind in {'select', 'single', 'multi'} else ('minimum', 'maximum', 'step') if kind in {'number', 'slider'} else ())
        variants.append(obj(properties, required))
    return {'anyOf': variants}


@dataclass(frozen=True, slots=True)
class ComponentSpec:
    """扩展组件必须声明明确的 props Schema，不能使用任意对象。"""
    name: str
    props: Schema


REGISTRY: dict[str, ComponentSpec] = {}


def register(name: str, props: Schema) -> None:
    """只供源码注册，模型无法新增类型或覆盖已有类型。"""
    if name in REGISTRY:
        raise ValueError('组件类型已注册')
    REGISTRY[name] = ComponentSpec(name, deepcopy(props))


register('tabs', obj({'items': array(ITEM, 8, 2), 'default_id': ID}, ('items',)))
register('chart', {'anyOf': [CHART, obj({'dataset': ID, 'kind': enum('bar', 'line', 'pie', 'donut', 'hbar')})]})
register('calculator', {'anyOf': [obj({'template': {'type': 'string', 'const': name}, 'values': obj(fields)})
    for name, fields in {
        'energy_recovery': {'current': number(), 'maximum': number(1), 'minutes_per_point': number(0.01, 1440)},
        'pull_budget': {'currency': number(0, 1_000_000_000), 'cost_per_pull': number(1, 1_000_000), 'tickets': number()},
        'resource_cost': {'owned': number(), 'required': number(), 'per_run': number(0.001), 'cost_per_run': number()},
        'time_budget': {'tasks': number(), 'minutes_each': number(), 'break_minutes': number()},
    }.items()]})
register('form', obj({'mode': enum('local', 'agent'), 'fields': array(_fields(), 8)}))
register('checklist', {'anyOf': [obj({'origin': enum('planning', 'program', 'game'), 'items': array(obj({
    'id': ID, 'label': text(200), 'group': text(80, 0), 'done': {'anyOf': [{'type': 'boolean'}, {'type': 'null'}]}}, ('id', 'label', 'done')), 40)}), DATASET]})
register('flowchart', obj({'direction': enum('horizontal', 'vertical'), 'nodes': array(ITEM, 24, 2),
                          'edges': array(obj({'from': ID, 'to': ID, 'label': text(80, 0)}, ('from', 'to')), 40),
                          'current': ID}, ('direction', 'nodes', 'edges')))
register('timeline', obj({'events': array(obj({'id': ID, 'time': text(100), 'title': text(120),
    'content': text(3000), 'status': enum('planned', 'running', 'complete', 'unknown'), 'accent': ACCENT},
    ('id', 'time', 'title', 'content', 'status')), 40)}))
register('comparison', obj({'objects': array(obj({'id': ID, 'label': text(100), 'accent': ACCENT}, ('id', 'label')), 4, 2),
    'rows': array(obj({'label': text(100), 'values': array({'anyOf': [text(1200, 0), NULLABLE_NUMBER]}, 4, 2)}), 30)}))
register('dashboard', {'anyOf': [obj({'metrics': array(METRIC, 12), 'chart': CHART}, ('metrics',)), DATASET]})


def component_schema() -> Schema:
    """每种 type 对应独立且封闭的 props，工具侧不能混淆字段。"""
    return {'anyOf': [obj({'component_id': ID, 'type': {'type': 'string', 'const': name},
                           'title': text(120), 'description': text(1000, 0), 'source': SOURCE,
                           'props': spec.props}, ('component_id', 'type', 'title', 'props'))
                      for name, spec in REGISTRY.items()]}


UI_SCHEMA: Schema = obj({'schema_version': {'type': 'integer', 'const': 1},
                         'layout': enum('vertical', 'columns'), 'components': array(component_schema(), 6)})
