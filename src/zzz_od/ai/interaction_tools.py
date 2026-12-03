"""向用户提问的有限协议；回答不会授权任何游戏或计划写操作。"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

QUESTION_TOOL_DEFINITION: dict[str, Any] = {'type': 'function', 'function': {
    'name': 'ask_user_question',
    'description': '当需要用户决定时间、目标或偏好且上下文没有答案时，展示一个问题与 2 至 5 个选项；可允许自行填写。收到答案后继续同一轮，不要把选择当作操作授权，不重复提问已知信息。',
    'parameters': {'type': 'object', 'properties': {
        'question': {'type': 'string', 'minLength': 1, 'maxLength': 500},
        'options': {'type': 'array', 'minItems': 2, 'maxItems': 5, 'items': {
            'type': 'object', 'properties': {
                'id': {'type': 'string', 'pattern': '^[A-Za-z0-9_-]{1,40}$'},
                'label': {'type': 'string', 'minLength': 1, 'maxLength': 80},
                'description': {'type': 'string', 'maxLength': 200},
            }, 'required': ['id', 'label'], 'additionalProperties': False}},
        'allow_custom': {'type': 'boolean', 'description': '默认允许用户自行填写'},
    }, 'required': ['question', 'options'], 'additionalProperties': False},
}}


@dataclass(frozen=True, slots=True)
class QuestionOption:
    """选项 ID 仅用于协议，用户可见文字独立保存。"""
    id: str
    label: str
    description: str


@dataclass(frozen=True, slots=True)
class Question:
    """校验后的不可变问题快照，防止展示后被模型参数修改。"""
    question: str
    options: tuple[QuestionOption, ...]
    allow_custom: bool

    @classmethod
    def parse(cls, arguments: dict[str, Any]) -> Question:
        """模型 schema 不能替代执行边界校验。"""
        if not isinstance(arguments, dict) or set(arguments) - {'question', 'options', 'allow_custom'}:
            raise ValueError('提问包含未知参数')
        text, options, custom = arguments.get('question'), arguments.get('options'), arguments.get('allow_custom', True)
        if (not isinstance(text, str) or not text.strip() or len(text) > 500
                or not isinstance(options, list) or not 2 <= len(options) <= 5 or type(custom) is not bool):
            raise ValueError('提问需要 1 至 500 字的问题和 2 至 5 个选项')
        values: list[QuestionOption] = []
        for item in options:
            if (not isinstance(item, dict) or set(item) - {'id', 'label', 'description'}
                    or not isinstance(item.get('id'), str) or re.fullmatch('[A-Za-z0-9_-]{1,40}', item['id']) is None
                    or not isinstance(item.get('label'), str) or not item['label'].strip() or len(item['label']) > 80
                    or not isinstance(item.get('description', ''), str) or len(item.get('description', '')) > 200):
                raise ValueError('提问选项格式无效')
            value = QuestionOption(item['id'], item['label'].strip(), item.get('description', '').strip())
            if any(old.id == value.id or old.label.casefold() == value.label.casefold() for old in values):
                raise ValueError('提问选项不能重复')
            values.append(value)
        return cls(text.strip(), tuple(values), custom)

    def snapshot(self) -> dict[str, Any]:
        """页面只拿到独立副本。"""
        return {'question': self.question, 'options': [asdict(option) for option in self.options],
                'allow_custom': self.allow_custom}

    def answer(self, choice_id: str | None, text: str) -> dict[str, Any]:
        """明确选择或自行填写二选一，无默认自动提交。"""
        if not isinstance(text, str) or len(text) > 2000:
            raise ValueError('自行填写的回答须在 2000 字以内')
        selected = next((option for option in self.options if option.id == choice_id), None)
        if choice_id is not None:
            if selected is None or text.strip():
                raise ValueError('请选择有效选项，或清除选项后自行填写')
            answer = selected.label
        elif not self.allow_custom or not text.strip():
            raise ValueError('请选择一个选项，或填写自己的回答')
        else:
            answer = text.strip()
        return {'ok': True, 'state': 'answered', 'question': self.question, 'choice_id': choice_id,
                'answer': answer, 'custom': choice_id is None}
