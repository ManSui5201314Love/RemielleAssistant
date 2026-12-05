"""DeepSeek 官方流式协议；不记录请求正文、密钥或内部推理。"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Event
from typing import Any

import requests

MODELS: dict[str, str] = {'v4': 'deepseek-flash', 'v4-pro': 'deepseek-v4-pro'}
INTENSITIES: tuple[str, ...] = ('none', 'low', 'high', 'max')
OUTPUT_TOKENS: dict[str, int] = {'none': 8192, 'low': 65536, 'high': 65536, 'max': 131072}


class ProviderError(RuntimeError):
    """可以直接给用户展示的、已去除敏感内容的错误。"""


class Cancelled(RuntimeError):
    """用户取消本轮生成，不代表停止游戏任务。"""


@dataclass(frozen=True, slots=True)
class ToolCall:
    """尚未信任或执行的模型工具请求。"""

    id: str
    name: str
    arguments: str


@dataclass(slots=True)
class Reply:
    """一轮完整返回，内部推理只供协议续接，不显示到界面。"""

    content: str
    tools: list[ToolCall] = field(default_factory=list)
    reasoning: str = ''


class DeepSeekProvider:
    """一个实例仅用于一轮 Agent 会话，不自动重试收费请求。"""

    def __init__(self, key: str, model: str, intensity: str,
                 post: Callable[..., Any] | None = None) -> None:
        if model not in MODELS or intensity not in INTENSITIES:
            raise ValueError('请选择有效的模型与结使化程度')
        if not key.strip():
            raise ProviderError('请先在 API 连接中保存 DeepSeek 密钥')
        self._key: str = key.strip()
        self.model: str = model
        self.intensity: str = intensity
        self._post: Callable[..., Any] = post or requests.post

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                 cancel: Event, delta: Callable[[str], None]) -> Reply:
        """只接受带完整结束标记的响应，截断的工具参数不能交给 Agent。"""
        if cancel.is_set():
            raise Cancelled()
        body: dict[str, Any] = {
            'model': MODELS[self.model], 'messages': messages, 'stream': True,
            'max_tokens': OUTPUT_TOKENS[self.intensity], 'reasoning_effort': self.intensity,
            'thinking': {'type': 'disabled' if self.intensity == 'none' else 'enabled'},
        }
        if tools:
            body['tools'] = tools
        response: Any = None
        try:
            response = self._post(
                'https://api.deepseek.com/chat/completions', json=body,
                headers={'Authorization': f'Bearer {self._key}', 'Accept': 'text/event-stream'},
                stream=True, timeout=(10, 20), allow_redirects=False,
            )
            if response.status_code != 200:
                reasons = {401: 'DeepSeek 密钥无效，请重新保存密钥', 402: 'DeepSeek 账户余额不足',
                           403: 'DeepSeek 拒绝了此请求，请检查账户权限',
                           429: 'DeepSeek 请求过于频繁，请稍后再试'}
                raise ProviderError(reasons.get(response.status_code, f'DeepSeek 服务暂不可用（HTTP {response.status_code}）'))
            return self._read(response, cancel, delta, 600 if self.intensity == 'max' else 300)
        except (requests.RequestException, OSError) as error:
            if cancel.is_set():
                raise Cancelled() from None
            raise ProviderError('连接 DeepSeek 失败或等待超时，本轮未自动重试，请检查网络后重试') from error
        finally:
            if response is not None:
                response.close()

    @staticmethod
    def _read(response: Any, cancel: Event, delta: Callable[[str], None], maximum_seconds: int = 300) -> Reply:
        """累积 SSE 的内容和工具分片，限制响应体积与总等待时间。"""
        content, reasoning = '', ''
        calls: dict[int, dict[str, str]] = {}
        finish: str | None = None
        done = False
        size = 0
        deadline = time.monotonic() + maximum_seconds
        try:
            for raw in response.iter_lines():
                if cancel.is_set():
                    raise Cancelled()
                if time.monotonic() > deadline:
                    raise ProviderError('本轮思考等待时间过长，请重试或降低结使化程度')
                size += len(raw)
                if size > 64_000_000:
                    raise ProviderError('模型返回内容过大，本轮已停止')
                line = raw.decode('utf-8') if isinstance(raw, bytes) else raw
                if not line.startswith('data:'):
                    continue
                payload = line[5:].strip()
                if payload == '[DONE]':
                    done = True
                    break
                data = json.loads(payload)
                if not isinstance(data, dict) or 'error' in data:
                    raise ValueError('响应包含服务错误')
                choices = data.get('choices', [])
                if not choices:  # usage 帧不含候选回答。
                    continue
                if len(choices) != 1 or choices[0].get('index') != 0:
                    raise ValueError('候选回答格式无效')
                choice = choices[0]
                part = choice.get('delta', {})
                if not isinstance(part, dict):
                    raise ValueError('响应分片格式无效')
                for key in ('content', 'reasoning_content'):
                    value = part.get(key)
                    if value is not None and not isinstance(value, str):
                        raise ValueError('响应内容类型无效')
                if part.get('content'):
                    content += part['content']
                    delta(part['content'])
                reasoning += part.get('reasoning_content') or ''
                for item in part.get('tool_calls') or []:
                    index = item.get('index')
                    if type(index) is not int or not 0 <= index < 8:
                        raise ValueError('工具序号无效')
                    call = calls.setdefault(index, {'id': '', 'name': '', 'arguments': ''})
                    if item.get('id') is not None and not isinstance(item['id'], str):
                        raise ValueError('工具编号类型无效')
                    if item.get('id'):
                        if call['id'] and item['id'] != call['id']:
                            raise ValueError('工具编号发生变化')
                        call['id'] = item['id']
                    function = item.get('function') or {}
                    for key in ('name', 'arguments'):
                        value = function.get(key, '')
                        if not isinstance(value, str):
                            raise ValueError('工具分片类型无效')
                        call[key] += value
                if choice.get('finish_reason') is not None:
                    if finish is not None:
                        raise ValueError('重复结束帧')
                    finish = choice['finish_reason']
            if cancel.is_set():
                raise Cancelled()
            if not done or finish not in {'stop', 'tool_calls'}:
                raise ProviderError('回答未完整生成，本轮内容不会作为已完成对话保存，请重试')
            result = [ToolCall(**call) for call in calls.values()]
            if finish == 'tool_calls':
                if not result or any(not call.id or not call.name for call in result) or len({call.id for call in result}) != len(result):
                    raise ValueError('工具返回缺少唯一编号或名称')
            elif result or not content.strip():
                raise ValueError('回答为空或结束状态与工具不一致')
            return Reply(content, result, reasoning)
        except (ValueError, TypeError, KeyError, AttributeError, UnicodeError) as error:
            raise ProviderError('DeepSeek 返回格式异常，本轮未执行未完成的工具请求') from error
