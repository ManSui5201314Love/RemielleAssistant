"""统一展示工具、有限内容顺序和组件状态，复用会话文件持久化。"""
from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from zzz_od.ai.generative_ui.calculators import calculate
from zzz_od.ai.generative_ui.datasets import DataCatalog
from zzz_od.ai.generative_ui.schema import REGISTRY, UI_SCHEMA
from zzz_od.ai.generative_ui.state import initial_state, validate_state
from zzz_od.ai.generative_ui.state import validate_form_values as validate_form_values
from zzz_od.ai.generative_ui.validator import (
    bounded,
    unique_ids,
    validate,
    validate_component,
)

UI_TOOL_DEFINITION: dict[str, Any] = {'type': 'function', 'function': {
    'name': 'render_ui',
    'description': '在回答当前位置展示原生交互组件；之后继续正文。按需选择 tabs 分工/切换、chart 数据图表、calculator 本地计算、form 提问、checklist 规划、flowchart 流程、timeline 时间轴、comparison 对比、dashboard 看板。普通闲聊不用。每次1至6个、每轮最多12个，component_id须稳定且唯一。layout=columns最多两列、窄窗自动纵向。点击与计算只更新本地状态，不授权或执行游戏操作。账号统计优先先查询工具，再用返回的 ui_datasets.id 作为 props.dataset；禁止编造账号数据或将本轮调频范围当成全部历史。自己整理的图表必须写source与scope，示例明确标注example。form mode=agent等待用户明确提交，回答不等于操作授权；mode=local只在本地使用。禁止索要密钥或Cookie。',
    'parameters': deepcopy(UI_SCHEMA),
}}


def component_types() -> set[str]:
    return set(REGISTRY)


def parse_ui(arguments: Any, catalog: DataCatalog | None = None) -> dict[str, Any]:
    """在展示边界再次校验完整参数，所有引用先解析为有限数据。"""
    bounded(arguments, 96_000)
    validate(arguments, UI_SCHEMA)
    result = deepcopy(arguments)
    unique_ids(result['components'], 'component_id')
    forms = 0
    for component in result['components']:
        validate_component(component)
        kind, props = component['type'], component['props']
        if 'dataset' in props:
            if catalog is None:
                raise ValueError('缺少当前轮的查询数据，请先调用只读工具')
            resolved, source = catalog.resolve(props['dataset'], kind)
            if kind == 'chart':
                resolved['kind'] = props['kind']
            component.update(props=resolved, source=source)
        elif component.get('source', {}).get('kind') == 'web':
            if catalog is None or not isinstance(component['source'].get('ref'), str):
                raise ValueError('网络资料组件需要本轮实际返回的来源编号')
            component['source'] = catalog.resolve_web_source(component['source']['ref'])
        elif component.get('source', {}).get('kind') == 'tool':
            raise ValueError('实际工具数据请通过 props.dataset 引用，不接受模型填写的工具来源')
        elif kind == 'chart' or kind == 'dashboard' and 'chart' in props:
            if 'source' not in component:
                raise ValueError('数据图表必须标记来源和统计范围')
        if kind == 'calculator':
            calculate(props['template'], props['values'])
        if kind == 'form' and props['mode'] == 'agent':
            forms += 1
        validate_component(component)
    if forms > 1:
        raise ValueError('同一时刻只能等待一张 Agent 表单')
    return result


class UIStateManager:
    """一条回答内的独立状态；不拥有网络、账号读取或任务权限。"""

    def __init__(self, response_id: str) -> None:
        if not isinstance(response_id, str) or re.fullmatch('[a-f0-9]{32}', response_id) is None:
            raise ValueError('回复身份无效')
        self.response_id: str = response_id
        self._components: list[dict[str, Any]] = []
        self._blocks: list[dict[str, Any]] = []
        self._states: dict[str, dict[str, Any]] = {}

    def append_text(self, content: str) -> None:
        """每段完整正文只归档一次；流式末段由现有正文控件增量显示。"""
        if not content:
            return
        if not isinstance(content, str) or sum(len(block.get('text', '')) for block in self._blocks) + len(content) > 120_000:
            raise ValueError('本轮可见文字过长')
        if self._blocks and self._blocks[-1]['kind'] == 'text':
            self._blocks[-1]['text'] += content
        else:
            self._blocks.append({'kind': 'text', 'text': content})

    def add(self, arguments: dict[str, Any], catalog: DataCatalog | None = None) -> list[str]:
        """整批先校验后提交；相同编号同数据幂等，不覆盖用户状态。"""
        data = parse_ui(arguments, catalog)
        existing = {component['component_id']: component for component in self._components}
        incoming: list[dict[str, Any]] = []
        for component in data['components']:
            identity = component['component_id']
            if identity in existing:
                if existing[identity] != component:
                    raise ValueError('同一组件编号不能代表不同内容，请使用新编号')
            else:
                incoming.append(component)
        if len(self._components) + len(incoming) > 12:
            raise ValueError('每轮最多展示 12 个组件，请整理已有内容')
        bounded([*self._components, *incoming], 128_000)
        if incoming:
            self._components.extend(incoming)
            for component in incoming:
                self._states[component['component_id']] = initial_state(component)
            self._blocks.append({'kind': 'components', 'layout': data['layout'],
                                 'ids': [component['component_id'] for component in incoming]})
        return [component['component_id'] for component in data['components']]

    def update(self, component_id: str, state: dict[str, Any]) -> dict[str, Any]:
        component = next((item for item in self._components if item['component_id'] == component_id), None)
        if component is None:
            raise ValueError('组件已经不存在')
        updated = validate_state(component, state)
        self._states[component_id] = updated
        return deepcopy(updated)

    def document(self) -> dict[str, Any]:
        """返回独立快照，Qt 和磁盘不能修改运行中的协议。"""
        return deepcopy({'schema_version': 1, 'response_id': self.response_id,
                         'components': self._components, 'blocks': self._blocks, 'states': self._states})


def restore_document(raw: Any) -> dict[str, Any]:
    """单个坏组件安全回退，旧正文及其他组件继续可读，不改原文件。"""
    fallback: list[str] = []
    empty: dict[str, Any] = {'schema_version': 1, 'response_id': '', 'components': [], 'blocks': [], 'states': {}, 'fallbacks': fallback}
    try:
        bounded(raw, 640_000)
        if (not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1
                or not isinstance(raw.get('response_id'), str) or re.fullmatch('[a-f0-9]{32}', raw['response_id']) is None
                or not isinstance(raw.get('components'), list) or len(raw['components']) > 12
                or not isinstance(raw.get('blocks'), list) or len(raw['blocks']) > 64
                or not isinstance(raw.get('states'), dict)):
            raise ValueError('界面版本暂不支持或数据损坏')
        empty['response_id'] = raw['response_id']
        seen: set[str] = set()
        for component in raw['components']:
            try:
                validate_component(component)
                if 'dataset' in component['props'] or component['component_id'] in seen:
                    raise ValueError('组件未解析或编号重复')
                identity = component['component_id']
                state = validate_state(component, raw['states'].get(identity, {}))
            except (ValueError, KeyError, TypeError):
                fallback.append('一段交互内容无法读取，正文仍可查看。')
                continue
            empty['components'].append(deepcopy(component))
            empty['states'][identity] = state
            seen.add(identity)
        text_size = 0
        for block in raw['blocks']:
            if isinstance(block, dict) and set(block) == {'kind', 'text'} and block.get('kind') == 'text' and isinstance(block['text'], str):
                text_size += len(block['text'])
                if text_size <= 120_000:
                    empty['blocks'].append(deepcopy(block))
            elif (isinstance(block, dict) and set(block) == {'kind', 'layout', 'ids'} and block.get('kind') == 'components'
                  and isinstance(block.get('layout'), str) and block['layout'] in {'vertical', 'columns'} and isinstance(block.get('ids'), list)
                  and 1 <= len(block['ids']) <= 6 and all(isinstance(identity, str) for identity in block['ids'])):
                identities = list(dict.fromkeys(identity for identity in block['ids'] if identity in seen))
                if identities:
                    empty['blocks'].append({**block, 'ids': identities})
            else:
                fallback.append('一段交互排版无法读取。')
        return empty
    except (ValueError, OverflowError):
        fallback.append('这段交互内容版本暂不支持或数据损坏，原聊天文字仍可查看。')
        return empty


def validate_document(raw: Any) -> None:
    """新写入必须完整；只有历史读取允许逐个降级。"""
    if not isinstance(raw, dict) or set(raw) != {'schema_version', 'response_id', 'components', 'blocks', 'states'}:
        raise ValueError('交互记录包含未知字段或缺少必要字段')
    restored = restore_document(raw)
    if (restored['fallbacks'] or restored['components'] != raw['components'] or restored['blocks'] != raw['blocks']
            or restored['states'] != raw['states']):
        raise ValueError('生成式界面数据无效，原会话已保留')
