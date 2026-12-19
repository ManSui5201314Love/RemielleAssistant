"""有界工具对话循环，角色文本不能直接执行游戏动作。"""
from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from threading import Event
from typing import Any, Protocol

from zzz_od.ai.desktop_tools import DESKTOP_NAMES
from zzz_od.ai.provider import Cancelled, ProviderError, Reply
from zzz_od.ai.web_tools import WEB_TOOL_NAMES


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
        self.used_desktop = False

    def run(self, messages: list[dict[str, Any]], cancel: Event,
            delta: Callable[[str], None], activity: Callable[[str], None],
            round_started: Callable[[], None] | None = None) -> str:
        """工具结果以 tool 角色续接；同轮重复编号不重复产生副作用。"""
        context = deepcopy(messages)
        self.generated = []
        self.used_desktop = False
        seen: dict[str, tuple[str, str, dict[str, Any]]] = {}
        registered = {item['function']['name'] for item in self.tools}
        once: dict[tuple[str, str], dict[str, Any]] = {}
        web_results: dict[tuple[str, str], dict[str, Any]] = {}
        once_names = {*DESKTOP_NAMES - {'desktop_list', 'desktop_read'}, 'draft_task_plan', 'start_task', 'retry_task_item', 'open_task_settings', 'control_task', 'save_schedule', 'delete_schedule', 'ask_user_question', 'render_ui', 'remember_memory', 'forget_memory'}
        calls = 0
        budget_exhausted = False
        for request_index in range(8):
            if cancel.is_set():
                raise Cancelled()
            if round_started is not None:
                round_started()
            # 第八次请求只收尾；工具预算先耗尽时也预留一次模型总结。
            summarizing = request_index == 7 or calls >= 24 or budget_exhausted
            request_context = context
            if summarizing:
                activity('正在整理已查到的结果…')
                request_context = [*context, {'role': 'system', 'content': (
                    '本轮已到工具或请求预算上限，现在只总结已有资料，不再调用任何工具。'
                    '请直接回答用户的问题，区分已核实资料、未知和失败；资料不足时明确说明，'
                    '不要猜测或声称未执行的操作已经完成。'
                )}]
            else:
                activity('蕾米埃尔正在想一想…')
            reply = self.provider.complete(request_context, [] if summarizing else self.tools, cancel, delta)
            if cancel.is_set():
                raise Cancelled()
            if len(reply.tools) > 8:
                raise ProviderError('本轮工具调用已达上限，请先整理已有结果，再继续提出需求')
            # 整批拒绝超额请求，既不部分执行，也不留下缺失的 tool 回复。
            over_budget = not summarizing and calls + len(reply.tools) > 24
            if not summarizing and not over_budget:
                calls += len(reply.tools)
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
                if call.name in DESKTOP_NAMES:
                    self.used_desktop = True
                if cancel.is_set():
                    raise Cancelled()
                previous = seen.get(call.id)
                if previous is not None:
                    if previous[:2] != (call.name, call.arguments):
                        raise ProviderError('模型重复使用了不一致的工具编号，本轮已停止')
                    result = previous[2]
                elif summarizing or over_budget:
                    result = {'ok': False, 'state': 'not_executed',
                              'error': '本轮工具预算已达上限，此请求未执行；请总结已有结果'}
                else:
                    try:
                        arguments = parse_arguments(call.arguments)
                    except (ValueError, RecursionError):
                        result = {'ok': False, 'error': '工具参数格式无效，请根据工具定义重新生成'}
                    else:
                        identity = (call.name, json.dumps(arguments, sort_keys=True, ensure_ascii=False, allow_nan=False))
                        if call.name not in registered:
                            result = {'ok': False, 'error': '此工具不在当前允许的列表中，请使用已注册工具'}
                        elif call.name in once_names and identity in once:
                            result = once[identity]
                        elif call.name in WEB_TOOL_NAMES and identity in web_results:
                            result = deepcopy(web_results[identity])
                        else:
                            activity('正在核对工具请求…')
                            result = self.execute(call.name, arguments, cancel)
                            if not isinstance(result, dict):
                                raise ProviderError('工具没有返回有效结果，本轮已停止')
                            if call.name in once_names:
                                once[identity] = result
                            if call.name in WEB_TOOL_NAMES and result.get('ok') is True:
                                web_results[identity] = deepcopy(result)
                    seen[call.id] = (call.name, call.arguments, result)
                tool = {'role': 'tool', 'tool_call_id': call.id,
                        'content': json.dumps(result, ensure_ascii=False, allow_nan=False)}
                context.append(tool)
                self.generated.append(tool)
            if summarizing:
                raise ProviderError('本轮已到上限，模型未遵守只总结的要求；额外工具请求均未执行，请缩小需求后重试')
            budget_exhausted = over_budget
        raise ProviderError('本轮工具请求次数过多，已停止。请把需求分成更明确的小步骤')
