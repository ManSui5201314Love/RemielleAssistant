"""有界工具对话循环，角色文本不能直接执行游戏动作。"""
from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from threading import Event
from typing import Any, Protocol

from zzz_od.ai.provider import Cancelled, ProviderError, Reply


class Provider(Protocol):
    """模型适配器与业务的最小契约。"""

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                 cancel: Event, delta: Callable[[str], None]) -> Reply: ...


def parse_arguments(text: str) -> dict[str, Any]:
    """重复键与非有限数值也视为无效参数，不能悄悄改变模型请求的含义。"""
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        value: dict[str, Any] = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('工具参数包含重复字段')
            value[key] = item
        return value

    def invalid(value: str) -> None:
        raise ValueError('工具参数包含无效数值')

    if len(text) > 16_384:
        raise ValueError('工具参数过长')
    result = json.loads(text, object_pairs_hook=unique, parse_constant=invalid)
    if not isinstance(result, dict):
        raise ValueError('工具参数必须是对象')
    return result


class Agent:
    """只调用注册的业务工具，不解释代码、命令或文件路径。"""

    def __init__(self, provider: Provider,
                 execute: Callable[[str, dict[str, Any], Event], dict[str, Any]],
                 tools: list[dict[str, Any]]) -> None:
        self.provider: Provider = provider
        self.execute: Callable[[str, dict[str, Any], Event], dict[str, Any]] = execute
        self.tools: list[dict[str, Any]] = tools
        self.generated: list[dict[str, Any]] = []

    def run(self, messages: list[dict[str, Any]], cancel: Event,
            delta: Callable[[str], None], activity: Callable[[str], None]) -> str:
        """工具结果以 tool 角色续接；同轮重复编号不重复产生副作用。"""
        context = deepcopy(messages)
        self.generated = []
        seen: dict[str, tuple[str, str, dict[str, Any]]] = {}
        for _ in range(8):
            if cancel.is_set():
                raise Cancelled()
            activity('蕾米埃尔正在想一想…')
            reply = self.provider.complete(context, self.tools, cancel, delta)
            assistant: dict[str, Any] = {
                'role': 'assistant', 'content': reply.content or None,
                'reasoning_content': reply.reasoning,
            }
            if reply.tools:
                assistant['tool_calls'] = [{'id': call.id, 'type': 'function', 'function': {
                    'name': call.name, 'arguments': call.arguments}} for call in reply.tools]
            context.append(assistant)
            self.generated.append(assistant)
            if not reply.tools:
                return reply.content
            for call in reply.tools:
                if cancel.is_set():
                    raise Cancelled()
                previous = seen.get(call.id)
                if previous is not None:
                    if previous[:2] != (call.name, call.arguments):
                        raise ProviderError('模型重复使用了不一致的工具编号，本轮已停止')
                    result = previous[2]
                else:
                    try:
                        arguments = parse_arguments(call.arguments)
                    except (ValueError, RecursionError):
                        result = {'ok': False, 'error': '工具参数格式无效，请根据工具定义重新生成'}
                    else:
                        activity('正在核对工具请求…')
                        result = self.execute(call.name, arguments, cancel)
                    seen[call.id] = (call.name, call.arguments, result)
                tool = {'role': 'tool', 'tool_call_id': call.id,
                        'content': json.dumps(result, ensure_ascii=False, allow_nan=False)}
                context.append(tool)
                self.generated.append(tool)
        raise ProviderError('本轮工具请求次数过多，已停止。请把需求分成更明确的小步骤')
