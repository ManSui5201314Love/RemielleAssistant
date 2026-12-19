"""只实现本项目实际使用的 JSON Schema 关键字，不解析或执行表达式。"""
from __future__ import annotations

import json
import math
import re
from typing import Any

from zzz_od.ai.generative_ui.schema import REGISTRY, Schema, component_schema


def bounded(value: Any, limit: int = 128_000) -> None:
    """先限制结构深度、节点数、字符串与字节数，再进行业务校验。"""
    pending: list[tuple[Any, int]] = [(value, 0)]
    count = 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if depth > 12 or count > 8000:
            raise ValueError('界面数据结构过深或过大')
        if type(item) is dict:
            if any(not isinstance(key, str) or len(key) > 100 for key in item):
                raise ValueError('界面数据字段无效')
            pending.extend((child, depth + 1) for child in item.values())
        elif type(item) is list:
            pending.extend((child, depth + 1) for child in item)
        elif type(item) not in {str, int, float, bool, type(None)}:
            raise ValueError('界面数据只允许 JSON 值')
        elif isinstance(item, str) and len(item) > 120_000:
            raise ValueError('界面文字过长')
        elif type(item) in {float, int} and (abs(item) > 1e15 or type(item) is float and not math.isfinite(item)):
            raise ValueError('界面数值超出范围')
    if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')) > limit:
        raise ValueError('界面数据超过体积限制')


def validate(value: Any, schema: Schema, path: str = '参数') -> None:
    """同一 Schema 同时约束模型提示与真正执行，布尔不能冒充数值。"""
    if 'anyOf' in schema:
        for candidate in schema['anyOf']:
            try:
                validate(value, candidate, path)
                return
            except ValueError:
                continue
        raise ValueError(f'{path} 不符合此组件的参数格式')
    kind = schema.get('type')
    matches = {'object': type(value) is dict, 'array': type(value) is list, 'string': isinstance(value, str),
               'integer': type(value) is int, 'number': type(value) in {int, float} and abs(value) <= 1e15 and math.isfinite(value),
               'boolean': type(value) is bool, 'null': value is None}
    if kind is not None and not matches[kind]:
        raise ValueError(f'{path} 类型无效')
    if 'const' in schema and (type(value) is not type(schema['const']) or value != schema['const']):
        raise ValueError(f'{path} 版本或类型不受支持')
    if 'enum' in schema and value not in schema['enum']:
        raise ValueError(f'{path} 不在允许的选项中')
    if kind == 'object':
        fields = schema['properties']
        if set(value) - set(fields) or set(schema.get('required', [])) - set(value):
            raise ValueError(f'{path} 有未知字段或缺少必要字段')
        for key, child in value.items():
            validate(child, fields[key], f'{path}.{key}')
    elif kind == 'array':
        if not schema.get('minItems', 0) <= len(value) <= schema['maxItems']:
            raise ValueError(f'{path} 条目数量超限')
        for index, child in enumerate(value):
            validate(child, schema['items'], f'{path}[{index}]')
    elif kind == 'string':
        if not schema.get('minLength', 0) <= len(value) <= schema.get('maxLength', 120_000) or (
                schema.get('minLength', 0) and not value.strip()):
            raise ValueError(f'{path} 文字为空或过长')
        if 'pattern' in schema and re.fullmatch(schema['pattern'], value) is None:
            raise ValueError(f'{path} 编号格式无效')
    elif kind in {'number', 'integer'} and not schema.get('minimum', -math.inf) <= value <= schema.get('maximum', math.inf):
        raise ValueError(f'{path} 数值超出范围')


def unique_ids(items: list[dict[str, Any]], key: str = 'id') -> set[str]:
    identities = {item[key] for item in items}
    if len(identities) != len(items):
        raise ValueError('组件中的编号不能重复')
    return identities


def validate_component(component: Any) -> None:
    """Schema 之外检查引用完整性和业务语义，不接受隐式操作。"""
    bounded(component, 32_000)
    validate(component, component_schema())
    kind, props = component['type'], component['props']
    if kind not in REGISTRY:
        raise ValueError('组件尚未注册')
    if 'dataset' in props:
        return
    if kind == 'tabs':
        ids = unique_ids(props['items'])
        if props.get('default_id', props['items'][0]['id']) not in ids:
            raise ValueError('默认选项不存在')
    elif kind == 'chart':
        _chart(props)
    elif kind == 'form':
        unique_ids(props['fields'])
        for field in props['fields']:
            if re.search(r'密码|密钥|cookie|token|secret|api.?key', field['label'], re.IGNORECASE):
                raise ValueError('表单不能收集账号凭据，请使用专门的连接设置')
            if 'options' in field:
                unique_ids(field['options'])
            if 'minimum' in field and field['minimum'] >= field['maximum']:
                raise ValueError('输入范围必须从小到大')
    elif kind == 'checklist':
        unique_ids(props['items'])
        if props['origin'] == 'planning' and any(item['done'] is None for item in props['items']):
            raise ValueError('个人规划请明确使用勾选或未勾选；查询状态才可以是未知')
        if props['origin'] != 'planning' and component.get('source', {}).get('kind') != 'tool':
            raise ValueError('实际完成状态必须来自本轮工具快照')
    elif kind == 'flowchart':
        ids = unique_ids(props['nodes'])
        if any(edge['from'] not in ids or edge['to'] not in ids for edge in props['edges']) or props.get('current', props['nodes'][0]['id']) not in ids:
            raise ValueError('流程图引用了不存在的节点')
    elif kind == 'timeline':
        unique_ids(props['events'])
    elif kind == 'comparison':
        unique_ids(props['objects'])
        if any(len(row['values']) != len(props['objects']) for row in props['rows']):
            raise ValueError('每个对比项必须对应全部对象，未知值用 null')
    elif kind == 'dashboard':
        unique_ids(props['metrics'])
        if 'chart' in props:
            _chart(props['chart'])


def _chart(props: dict[str, Any]) -> None:
    if any(len(series['values']) != len(props['labels']) for series in props['series']):
        raise ValueError('图表数值必须与标签逐项对应')
    if len(props['labels']) * len(props['series']) > 240:
        raise ValueError('单个图表最多 240 个数据点')
    if props['kind'] in {'pie', 'donut'} and (len(props['series']) != 1 or any(
            value is not None and value < 0 for value in props['series'][0]['values'])):
        raise ValueError('饼图只支持一组非负数值')
    if not props['scope'].strip():
        raise ValueError('图表必须说明统计范围')
