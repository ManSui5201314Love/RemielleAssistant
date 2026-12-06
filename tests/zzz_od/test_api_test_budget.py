"""真实测试的预算必须先预留，异常和脚本重启不能重置累计费用。"""
import importlib.util
from decimal import Decimal
from pathlib import Path
from threading import Event

import pytest

from zzz_od.ai.provider import DeepSeekProvider, ProviderError


def budget_at(path, **options):
    module_path = Path(__file__).resolve().parents[2] / 'scripts/api_test_budget.py'
    spec = importlib.util.spec_from_file_location('api_test_budget', module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ApiTestBudget(path, **options)


def test_budget_rejects_before_http_if_reserved_output_can_exceed_limit(tmp_path):
    requests = []
    budget = budget_at(tmp_path / 'ledger.json', limit_cny=Decimal('0.01'), post=lambda *a, **kw: requests.append(kw))
    with pytest.raises(ProviderError, match='预算'):
        budget.post_model('https://api.deepseek.com/chat/completions', json={
            'model': 'deepseek-v4-pro', 'messages': [{'role': 'user', 'content': 'hi'}], 'max_tokens': 8192})
    assert not requests
    assert budget.summary()['requests'] == 0


def test_valid_usage_is_settled_and_survives_restart(tmp_path):
    import json
    class Response:
        status_code = 200
        def iter_lines(self):
            frames = [
                {'choices': [{'index': 0, 'delta': {'content': '我在。'}, 'finish_reason': None}]},
                {'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]},
                {'choices': [], 'usage': {'prompt_tokens': 100, 'completion_tokens': 10}}]
            for frame in frames:
                yield ('data: ' + json.dumps(frame, ensure_ascii=False)).encode()
            yield b'data: [DONE]'
        def close(self):
            return None
    sent = []
    def post(*args, **kwargs):
        sent.append(kwargs['json'])
        return Response()
    path = tmp_path / 'ledger.json'
    budget = budget_at(path, post=post)
    reply = DeepSeekProvider('offline-key', 'v4', 'none', post=budget.post_model).complete(
        [{'role': 'user', 'content': '你好'}], [], Event(), lambda text: None)
    assert reply.content == '我在。'
    assert sent[0]['stream_options']['include_usage'] is True
    restored = budget_at(path)
    assert Decimal(restored.summary()['spent_upper_cny']) == Decimal('0.00028')
    assert restored.summary()['requests'] == 1


def test_transport_failure_is_not_assumed_free_or_retried(tmp_path):
    import requests
    def fail(*args, **kwargs):
        raise requests.ConnectionError('offline')
    budget = budget_at(tmp_path / 'ledger.json', post=fail)
    with pytest.raises(requests.ConnectionError):
        budget.post_model('https://api.deepseek.com/chat/completions', json={
            'model': 'deepseek-flash', 'messages': [], 'max_tokens': 1024})
    summary = budget.summary()
    assert summary['requests'] == 1
    assert Decimal(summary['spent_upper_cny']) >= Decimal('0.008192')
    assert summary['requests_without_usage'] == 1


def test_bad_ledger_is_not_treated_as_unused_budget(tmp_path):
    path = tmp_path / 'ledger.json'
    path.write_text('{"spent_upper_cny":"not-a-number"}', encoding='utf-8')
    with pytest.raises(ProviderError, match='账本'):
        budget_at(path).summary()
