"""供模型讲解队伍与流程的有限图示数据，不接收代码、链接或操作。"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

DIAGRAM_TOOL_DEFINITION: dict[str, Any] = {'type': 'function', 'function': {
    'name': 'show_diagram',
    'description': '在当前回答中展示可点选的队伍分工或任务流程图。适合解释角色分工、出场顺序和流程衔接；普通聊天不用。仅讲解，不执行任务或变更配置。basis 简述说明依据与假设；实际拥有角色、运行结果必须先查询，不编造账号事实。每轮最多三张。',
    'parameters': {'type': 'object', 'additionalProperties': False,
        'properties': {
            'kind': {'type': 'string', 'enum': ['team', 'flow']},
            'title': {'type': 'string', 'minLength': 1, 'maxLength': 80},
            'basis': {'type': 'string', 'minLength': 1, 'maxLength': 300},
            'items': {'type': 'array', 'minItems': 2, 'maxItems': 8,
                'description': 'team 为两至三位队员；flow 为两至八个步骤，按出场或执行顺序排列。',
                'items': {'type': 'object', 'additionalProperties': False,
                    'properties': {'label': {'type': 'string', 'minLength': 1, 'maxLength': 60},
                                   'detail': {'type': 'string', 'minLength': 1, 'maxLength': 1200}},
                    'required': ['label', 'detail']}},
        }, 'required': ['kind', 'title', 'basis', 'items']},
}}


def _text(value: Any, limit: int) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit


def parse_diagram(arguments: Any) -> dict[str, Any]:
    """只接受固定图示结构；所有文本最终以普通文字呈现。"""
    if (not isinstance(arguments, dict) or set(arguments) != {'kind', 'title', 'basis', 'items'}
            or not isinstance(arguments['kind'], str) or arguments['kind'] not in {'team', 'flow'}
            or not _text(arguments['title'], 80) or not _text(arguments['basis'], 300)
            or not isinstance(arguments['items'], list)
            or not 2 <= len(arguments['items']) <= (3 if arguments['kind'] == 'team' else 8)):
        raise ValueError('图示需有标题、说明依据和两至三个队员或两至八个步骤')
    for item in arguments['items']:
        if (not isinstance(item, dict) or set(item) != {'label', 'detail'}
                or not _text(item['label'], 60) or not _text(item['detail'], 1200)):
            raise ValueError('图示条目需有有限长度的名称和讲解，不接受操作或代码字段')
    return deepcopy(arguments)


def validate_diagrams(diagrams: Any) -> None:
    """读取历史也重新验证，避免损坏或无界结构进入 Qt。"""
    if not isinstance(diagrams, list) or len(diagrams) > 3:
        raise ValueError('每轮最多展示三张图示')
    seen: set[str] = set()
    for diagram in diagrams:
        if (not isinstance(diagram, dict) or not isinstance(diagram.get('id'), str)
                or not 1 <= len(diagram['id']) <= 64 or diagram['id'] in seen):
            raise ValueError('图示编号无效或重复')
        parse_diagram({key: value for key, value in diagram.items() if key != 'id'})
        seen.add(diagram['id'])
