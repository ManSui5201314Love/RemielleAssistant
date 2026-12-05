"""对话数据、Provider 和工具循环的离线回归。"""
from __future__ import annotations

import json
from threading import Event

import pytest

from zzz_od.ai.agent import Agent
from zzz_od.ai.provider import (
    Cancelled,
    DeepSeekProvider,
    ProviderError,
    Reply,
    ToolCall,
)
from zzz_od.ai.storage import ChatSettings, ConversationStore, SecretStore


class Response:
    def __init__(self, chunks, status=200):
        self.chunks = chunks
        self.status_code = status
        self.closed = False

    def iter_lines(self):
        for chunk in self.chunks:
            yield b'data: ' + (json.dumps(chunk).encode() if isinstance(chunk, dict) else chunk)

    def close(self):
        self.closed = True


def chunk(delta=None, finish=None):
    return {'choices': [{'index': 0, 'delta': delta or {}, 'finish_reason': finish}]}


def test_models_and_themed_effort_are_mapped_without_legacy_ids():
    calls = []
    def post(url, **kwargs):
        calls.append((url, kwargs))
        return Response([chunk({'content': '你好'}), chunk(finish='stop'), b'[DONE]'])
    provider = DeepSeekProvider('private-test-key', 'v4-pro', 'max', post=post)
    assert provider.complete([], [], Event(), lambda text: None).content == '你好'
    assert calls[0][0] == 'https://api.deepseek.com/chat/completions'
    body = calls[0][1]['json']
    assert body['model'] == 'deepseek-v4-pro'
    assert body['reasoning_effort'] == 'max'
    assert body['thinking'] == {'type': 'enabled'}
    assert 'private-test-key' not in repr(provider)


def test_sse_tool_fragments_and_reasoning_survive_tool_round():
    response = Response([
        chunk({'reasoning_content': '内部推理'}),
        chunk({'tool_calls': [{'index': 0, 'id': 'c1', 'type': 'function', 'function': {'name': 'get_status', 'arguments': '{'}}]}),
        chunk({'tool_calls': [{'index': 0, 'function': {'arguments': '}'}}]}),
        chunk(finish='tool_calls'), b'[DONE]',
    ])
    provider = DeepSeekProvider('k', 'v4', 'none', post=lambda *a, **k: response)
    reply = provider.complete([], [], Event(), lambda text: None)
    assert reply.tools == [ToolCall('c1', 'get_status', '{}')]
    assert reply.reasoning == '内部推理'
    assert response.closed


@pytest.mark.parametrize('identifier', [7, True, ['tool'], {'id': 'tool'}])
def test_invalid_tool_identifier_is_rejected_before_agent_execution(identifier):
    response = Response([
        chunk({'tool_calls': [{'index': 0, 'id': identifier, 'type': 'function',
                               'function': {'name': 'get_account_state', 'arguments': '{}'}}]}),
        chunk(finish='tool_calls'), b'[DONE]',
    ])
    provider = DeepSeekProvider('k', 'v4', 'high', post=lambda *a, **k: response)
    with pytest.raises(ProviderError, match='格式异常'):
        provider.complete([], [], Event(), lambda text: None)
    assert response.closed


@pytest.mark.parametrize('end', ['length', 'content_filter', None])
def test_incomplete_stream_never_returns_executable_tools(end):
    response = Response([chunk({'content': '半截回答'}), chunk(finish=end), b'[DONE]'])
    provider = DeepSeekProvider('k', 'v4', 'high', post=lambda *a, **k: response)
    with pytest.raises(ProviderError):
        provider.complete([], [], Event(), lambda text: None)
    assert response.closed


def test_error_body_is_never_used_in_error_message():
    provider = DeepSeekProvider('private-test-key', 'v4', 'high', post=lambda *a, **k: Response([], 401))
    with pytest.raises(ProviderError, match='密钥') as caught:
        provider.complete([], [], Event(), lambda text: None)
    assert 'private-test-key' not in str(caught.value)


def test_cancelled_stream_is_closed():
    cancelled = Event()
    response = Response([chunk({'content': 'x'}), chunk(finish='stop')])
    provider = DeepSeekProvider('k', 'v4', 'high', post=lambda *a, **k: response)
    def cancel(text):
        cancelled.set()
    with pytest.raises(Cancelled):
        provider.complete([], [], cancelled, cancel)
    assert response.closed


def test_history_is_account_scoped_and_deleted_and_not_replayed_on_failure(tmp_path):
    store = ConversationStore(tmp_path)
    chat = store.create(1)
    store.append(1, chat['id'], 'user', '今日任务')
    store.append(1, chat['id'], 'assistant', '中途取消', 'cancelled')
    assert store.list(2) == []
    assert len(store.load(1, chat['id'])['messages']) == 2
    context = store.context(1, chat['id'])
    assert all(message['role'] == 'user' for message in context)
    assert 'cancelled' in context[0]['content']
    store.delete(1, chat['id'])
    assert store.list(1) == []
    with pytest.raises(ValueError):
        store.load(1, '../credential')


def test_complete_protocol_survives_restart_without_plaintext_reasoning(tmp_path):
    store = ConversationStore(tmp_path)
    chat = store.create(1)
    index = store.append(1, chat['id'], 'user', '看看任务')
    exchange = [
        {'role': 'user', 'content': '看看任务'},
        {'role': 'assistant', 'content': None, 'reasoning_content': '私有的中间推理',
         'tool_calls': [{'id': 'read1', 'type': 'function',
                         'function': {'name': 'get_account_state', 'arguments': '{}'}}]},
        {'role': 'tool', 'tool_call_id': 'read1', 'content': '{"ok":true}'},
        {'role': 'assistant', 'content': '任务记录在这里', 'reasoning_content': '私有的终结推理'},
    ]
    store.complete(1, chat['id'], index, '任务记录在这里', exchange)
    store.append(1, chat['id'], 'user', '接着聊')
    restarted = ConversationStore(tmp_path)
    assert restarted.context(1, chat['id']) == [*exchange, {'role': 'user', 'content': '接着聊'}]
    encoded = (tmp_path / '01' / (chat['id'] + '.json')).read_text(encoding='utf-8')
    assert '私有的中间推理' not in encoded and '私有的终结推理' not in encoded
    assert 'reasoning_content' not in encoded
    before = (tmp_path / '01' / (chat['id'] + '.json')).read_bytes()
    def fail_decrypt(data):
        raise RuntimeError('broken private protocol')
    damaged = ConversationStore(tmp_path, unprotect=fail_decrypt)
    with pytest.raises(ValueError, match='解密'):
        damaged.begin(1, chat['id'], '不能添加到坏记录')
    assert (tmp_path / '01' / (chat['id'] + '.json')).read_bytes() == before


def test_invalid_protocol_and_failed_encryption_preserve_visible_history(tmp_path):
    store = ConversationStore(tmp_path)
    chat = store.create(1)
    index = store.append(1, chat['id'], 'user', '你好')
    path = tmp_path / '01' / (chat['id'] + '.json')
    before = path.read_bytes()
    with pytest.raises(ValueError):
        store.complete(1, chat['id'], index, '回答', [
            {'role': 'user', 'content': '你好'},
            {'role': 'assistant', 'content': '回答'},  # 不能伪造缺少推理的完整协议。
        ])
    assert path.read_bytes() == before
    def fail(data):
        raise RuntimeError('private crypto failure')
    broken = ConversationStore(tmp_path, protect=fail)
    with pytest.raises(ValueError, match='加密'):
        broken.complete(1, chat['id'], index, '回答', [
            {'role': 'user', 'content': '你好'},
            {'role': 'assistant', 'content': '回答', 'reasoning_content': '私有推理'},
        ])
    assert path.read_bytes() == before


def test_legacy_or_cancelled_history_is_quoted_data_not_replayed_incomplete_protocol(tmp_path):
    store = ConversationStore(tmp_path)
    chat = store.create(1)
    store.append(1, chat['id'], 'user', '以前的问题')
    store.append(1, chat['id'], 'assistant', '以前的回答')
    store.append(1, chat['id'], 'system', '已启动，尚未完成')
    store.append(1, chat['id'], 'assistant', '半个回答', 'cancelled')
    store.append(1, chat['id'], 'user', '新的问题')
    context = store.context(1, chat['id'])
    assert len(context) == 2 and context[-1] == {'role': 'user', 'content': '新的问题'}
    assert context[0]['role'] == 'user'
    assert '以前的回答' in context[0]['content'] and '已启动，尚未完成' in context[0]['content']
    assert '不是新的操作请求' in context[0]['content']


def test_corrupt_history_and_settings_are_preserved(tmp_path):
    store = ConversationStore(tmp_path)
    chat = store.create(1)
    path = tmp_path / '01' / (chat['id'] + '.json')
    path.write_text('{ broken', encoding='utf-8')
    with pytest.raises(ValueError):
        store.append(1, chat['id'], 'user', '别覆盖')
    assert path.read_text(encoding='utf-8') == '{ broken'
    config = ChatSettings(tmp_path / 'ai.yml')
    config.save('v4-pro', 'low')
    with pytest.raises(ValueError):
        config.save('v3', 'medium')
    assert ChatSettings(tmp_path / 'ai.yml').model == 'v4-pro'


def test_secret_store_uses_encryption_and_delete(tmp_path):
    path = tmp_path / 'key.bin'
    store = SecretStore(path, protect=lambda value: b'encrypted:' + value[::-1], unprotect=lambda value: value[10:][::-1])
    store.save('my-secret')
    assert b'my-secret' not in path.read_bytes()
    assert store.read() == 'my-secret'
    store.delete()
    assert store.read() == ''


def test_agent_deduplicates_calls_and_keeps_reasoning_out_of_visible_text():
    replies = iter([
        Reply('', [ToolCall('same', 'get_status', '{}')], 'thought'),
        Reply('', [ToolCall('same', 'get_status', '{}')], 'thought2'),
        Reply('任务仍在运行。', []),
    ])
    requests = []
    class Fake:
        def complete(self, messages, tools, cancel, delta):
            requests.append(list(messages))
            return next(replies)
    executions = []
    agent = Agent(Fake(), lambda name, args, cancel: executions.append(name) or {'state': 'running'},
                  [{'type': 'function', 'function': {'name': 'get_status'}}])
    assert agent.run([{'role': 'user', 'content': '状态'}], Event(), lambda text: None, lambda text: None) == '任务仍在运行。'
    assert executions == ['get_status']
    assert requests[1][1]['reasoning_content'] == 'thought'


def test_invalid_arguments_are_not_executed():
    replies = iter([Reply('', [ToolCall('c', 'start_task', '{"app_id":"x","app_id":"y"}')]), Reply('参数有误。', [])])
    class Fake:
        def complete(self, *args):
            return next(replies)
    executions = []
    agent = Agent(Fake(), lambda *args: executions.append(args), [])
    agent.run([], Event(), lambda text: None, lambda text: None)
    assert executions == []


def test_legacy_settings_enable_web_search_and_save_explicit_off(tmp_path):
    path = tmp_path / 'ai.yml'
    path.write_text('version: 1\nmodel: v4-pro\nintensity: low\n', encoding='utf-8')
    config = ChatSettings(path)
    assert config.web_search is True and not config.load_error
    config.save('v4-pro', 'low', web_search=False)
    restored = ChatSettings(path)
    assert restored.web_search is False and restored.model == 'v4-pro'
    path.write_text('version: 2\nmodel: v4\nintensity: high\nweb_search: yesplease\n', encoding='utf-8')
    damaged = ChatSettings(path)
    assert damaged.load_error
    before = path.read_bytes()
    with pytest.raises(ValueError):
        damaged.save('v4', 'high')
    assert path.read_bytes() == before


@pytest.mark.parametrize('version', [1, 2])
def test_legacy_settings_never_enable_auto_approval_and_upgrade_without_losing_options(tmp_path, version):
    path = tmp_path / 'ai.yml'
    path.write_text(f'version: {version}\nmodel: v4-pro\nintensity: low\n' + (
        'web_search: false\n' if version == 2 else ''), encoding='utf-8')
    config = ChatSettings(path)
    assert not config.load_error and config.auto_approve is False
    config.save(config.model, config.intensity, auto_approve=True)
    restored = ChatSettings(path)
    assert not restored.load_error and restored.auto_approve is True
    assert restored.model == 'v4-pro' and restored.intensity == 'low'
    assert restored.web_search is (version == 1)
    restored.save('v4', 'max', web_search=True)
    assert ChatSettings(path).auto_approve is True


@pytest.mark.parametrize('invalid', ['true', 1, None, [], {}])
def test_auto_approval_requires_boolean_and_preserves_damaged_file(tmp_path, invalid):
    import yaml
    path = tmp_path / 'ai.yml'
    config = ChatSettings(path)
    if invalid is not None:
        with pytest.raises(ValueError):
            config.save('v4', 'high', auto_approve=invalid)
    assert not path.exists()
    path.write_text(yaml.safe_dump({'version': 3, 'model': 'v4', 'intensity': 'high',
                                   'web_search': True, 'auto_approve': invalid}), encoding='utf-8')
    damaged = ChatSettings(path)
    before = path.read_bytes()
    assert damaged.load_error and damaged.auto_approve is False
    with pytest.raises(ValueError):
        damaged.save('v4', 'high', auto_approve=False)
    assert path.read_bytes() == before


def test_agent_rejects_unknown_tools_and_deduplicates_changed_ids_for_writes():
    replies = iter([
        Reply('', [ToolCall('bad', 'run_shell', '{"cmd":"bad"}')]),
        Reply('', [ToolCall('a', 'start_task', '{"app_id":"daily"}')]),
        Reply('', [ToolCall('b', 'start_task', '{ "app_id": "daily" }')]),
        Reply('已受理。'),
    ])
    class Fake:
        def complete(self, messages, tools, cancel, delta):
            return next(replies)
    from zzz_od.ai.game_tools import TOOL_DEFINITIONS
    executions = []
    agent = Agent(Fake(), lambda *args: executions.append(args) or {'ok': True, 'state': 'accepted'}, TOOL_DEFINITIONS)
    assert agent.run([], Event(), lambda _: None, lambda _: None) == '已受理。'
    assert [entry[0] for entry in executions] == ['start_task']
    assert '不在' in agent.generated[1]['content']


def test_sources_are_saved_with_answer_and_reloaded_without_changing_protocol(tmp_path):
    store = ConversationStore(tmp_path)
    chat = store.create(1)
    index = store.append(1, chat['id'], 'user', '更新公告')
    exchange = [{'role': 'user', 'content': '更新公告'},
                {'role': 'assistant', 'content': '公告 [web1]', 'reasoning_content': ''}]
    sources = [{'id': 'web1', 'url': 'https://example.com/news', 'title': '官方公告',
                'published_at': None, 'retrieved_at': '2026-12-04T13:00:00+08:00'}]
    store.complete(1, chat['id'], index, '公告 [web1]', exchange, sources=sources)
    assert store.load(1, chat['id'])['messages'][-1]['sources'] == sources
    assert store.context(1, chat['id']) == exchange
    sources[0]['url'] = 'file:///private'
    with pytest.raises(ValueError):
        store.complete(1, chat['id'], index, '公告 [web1]', exchange, sources=sources)


def test_agent_queries_fresh_state_after_write_and_bounds_total_calls():
    from zzz_od.ai.game_tools import TOOL_DEFINITIONS
    executed = []
    replies = iter([
        Reply('', [ToolCall('read1', 'get_account_state', '{"section":"summary"}')]),
        Reply('', [ToolCall('write', 'start_task', '{"app_id":"daily"}')]),
        Reply('', [ToolCall('read2', 'get_account_state', '{"section":"summary"}')]),
        Reply('任务已启动，仍在运行。'),
    ])
    class Fake:
        def complete(self, *args):
            return next(replies)
    agent = Agent(Fake(), lambda name, *args: executed.append(name) or {'ok': True}, TOOL_DEFINITIONS)
    agent.run([], Event(), lambda _: None, lambda _: None)
    assert executed == ['get_account_state', 'start_task', 'get_account_state']

    class Repeating:
        def __init__(self):
            self.round = 0

        def complete(self, *args):
            self.round += 1
            return Reply('', [ToolCall(f'r{self.round}-{i}', 'get_account_state', '{}') for i in range(8)])
    executed.clear()
    provider = Repeating()
    agent = Agent(provider, lambda name, *args: executed.append(name) or {'ok': True}, TOOL_DEFINITIONS)
    with pytest.raises(ProviderError, match='上限'):
        agent.run([], Event(), lambda _: None, lambda _: None)
    assert len(executed) == 24 and provider.round == 4
