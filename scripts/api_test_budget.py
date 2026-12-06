"""真实验收专用的人民币预算账本；按高峰、缓存未命中费率保守计费。"""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import uuid4

import requests

from one_dragon.utils.file_lock import file_lock
from one_dragon.utils.local_storage import atomic_write
from zzz_od.ai.provider import ProviderError

RATES: dict[str, tuple[Decimal, Decimal]] = {
    'deepseek-flash': (Decimal('2'), Decimal('8')),
    'deepseek-v4-pro': (Decimal('9'), Decimal('27')),
}
MILLION: Decimal = Decimal('1000000')
MAXIMUM_REQUESTS: int = 128


class ApiTestBudget:
    """发请求前即记入全额预留；未收到用量的请求一直按预留扣减。"""

    def __init__(self, path: Path, limit_cny: Decimal = Decimal('30'),
                 post: Callable[..., Any] | None = None, maximum_output: int = 8192) -> None:
        if not limit_cny.is_finite() or not 0 < limit_cny <= 30 or not 1 <= maximum_output <= 8192:
            raise ValueError('测试预算或输出上限无效')
        self.path: Path = path
        self.limit: Decimal = limit_cny
        self.maximum_output: int = maximum_output
        self._post: Callable[..., Any] = post or requests.post

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {'version': 1, 'limit_cny': str(self.limit), 'entries': []}
        try:
            if self.path.stat().st_size > 1_000_000:
                raise ValueError()
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if (not isinstance(data, dict) or set(data) != {'version', 'limit_cny', 'entries'} or data['version'] != 1
                    or Decimal(data['limit_cny']) != self.limit or not isinstance(data['entries'], list) or len(data['entries']) > MAXIMUM_REQUESTS):
                raise ValueError()
            for item in data['entries']:
                reserved, spent = Decimal(item['reserved_cny']), Decimal(item['spent_cny'])
                if not reserved.is_finite() or not spent.is_finite() or not 0 <= spent <= reserved:
                    raise ValueError()
            return data
        except (OSError, ValueError, TypeError, KeyError, InvalidOperation, RecursionError) as error:
            raise ProviderError('API 预算账本无法读取，原文件已保留；不能按零费用重新开始') from error

    def _save(self, data: dict[str, Any]) -> None:
        atomic_write(self.path, json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8'))

    def _reserve(self, kind: str, model: str, cost: Decimal, input_bound: int = 0, output_limit: int = 0) -> str:
        with file_lock(self.path.with_suffix('.lock')):
            data = self._load()
            spent = sum((Decimal(item['spent_cny']) for item in data['entries']), Decimal('0'))
            if spent + cost > self.limit or len(data['entries']) >= MAXIMUM_REQUESTS:
                raise ProviderError('本轮 API 人民币预算或安全请求次数上限已到，未发送新的收费请求')
            identity = uuid4().hex
            data['entries'].append({'id': identity, 'kind': kind, 'model': model,
                'created_at': datetime.now(UTC).isoformat(), 'reserved_cny': str(cost),
                'spent_cny': str(cost), 'input_bound': input_bound, 'output_limit': output_limit, 'usage': None})
            self._save(data)
            return identity

    def _settle(self, identity: str, usage: Any) -> None:
        if not isinstance(usage, dict) or any(type(usage.get(key)) is not int or usage[key] < 0 for key in ('prompt_tokens', 'completion_tokens')):
            return
        with file_lock(self.path.with_suffix('.lock')):
            data = self._load()
            entry = next(item for item in data['entries'] if item['id'] == identity)
            if entry['usage'] is not None:
                return
            if usage['prompt_tokens'] > entry['input_bound'] or usage['completion_tokens'] > entry['output_limit']:
                raise ProviderError('服务端用量超出本轮请求预留边界，已停止继续测试，请核对账单')
            incoming, outgoing = RATES[entry['model']]
            cost = (Decimal(usage['prompt_tokens']) * incoming + Decimal(usage['completion_tokens']) * outgoing) / MILLION
            entry['spent_cny'] = str(cost)
            entry['usage'] = {key: usage[key] for key in ('prompt_tokens', 'completion_tokens')}
            self._save(data)

    def post_model(self, url: str, **kwargs: Any) -> Any:
        if url != 'https://api.deepseek.com/chat/completions':
            raise ProviderError('预算测试仅允许指定的官方模型接口')
        body = dict(kwargs['json'])
        model = body.get('model')
        if model not in RATES or type(body.get('max_tokens')) is not int or body['max_tokens'] <= 0:
            raise ProviderError('预算测试模型或输出范围无效')
        body['max_tokens'] = min(body['max_tokens'], self.maximum_output)
        body['stream_options'] = {'include_usage': True}
        # UTF-8 字节数覆盖文本 token；另给消息边界和工具编码留出保守余量。
        input_bound = len(json.dumps(body, ensure_ascii=False).encode('utf-8')) + 2048 + 512 * len(body.get('messages', [])) + 512 * len(body.get('tools', []))
        incoming, outgoing = RATES[model]
        cost = (Decimal(input_bound) * incoming + Decimal(body['max_tokens']) * outgoing) / MILLION
        identity = self._reserve('model', model, cost, input_bound, body['max_tokens'])
        kwargs['json'] = body
        response = self._post(url, **kwargs)
        return _UsageResponse(response, lambda usage: self._settle(identity, usage))

    def post_web(self, url: str, **kwargs: Any) -> Any:
        if url not in {'https://api.deepseek.com/v1/tools/search', 'https://api.deepseek.com/v1/tools/fetch'}:
            raise ProviderError('预算测试仅允许指定的官方搜索和读取接口')
        self._reserve('web', '', Decimal('0.005'))
        return self._post(url, **kwargs)

    def summary(self) -> dict[str, Any]:
        with file_lock(self.path.with_suffix('.lock')):
            data = self._load()
        spent = sum((Decimal(item['spent_cny']) for item in data['entries']), Decimal('0'))
        return {'limit_cny': str(self.limit), 'spent_upper_cny': str(spent), 'remaining_cny': str(self.limit - spent),
                'requests': len(data['entries']), 'model_requests': sum(item['kind'] == 'model' for item in data['entries']),
                'web_requests': sum(item['kind'] == 'web' for item in data['entries']),
                'requests_without_usage': sum(item['kind'] == 'model' and item['usage'] is None for item in data['entries']),
                'prompt_tokens': sum(item['usage']['prompt_tokens'] for item in data['entries'] if item['usage']),
                'completion_tokens': sum(item['usage']['completion_tokens'] for item in data['entries'] if item['usage'])}


class _UsageResponse:
    """仅取用量字段，其他流式数据原样交给正式 Provider，不记录正文或推理。"""

    def __init__(self, response: Any, settle: Callable[[Any], None]) -> None:
        self.response: Any = response
        self.settle: Callable[[Any], None] = settle
        self.status_code: int = response.status_code

    def iter_lines(self) -> Iterator[Any]:
        for raw in self.response.iter_lines():
            line = raw.decode('utf-8') if isinstance(raw, bytes) else raw
            if line.startswith('data:'):
                try:
                    payload = json.loads(line[5:].strip())
                except (ValueError, RecursionError):
                    payload = None
                if isinstance(payload, dict) and 'usage' in payload:
                    self.settle(payload['usage'])
            yield raw

    def close(self) -> None:
        self.response.close()
