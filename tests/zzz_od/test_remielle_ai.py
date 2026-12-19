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


def test_conversation_list_only_loads_changed_files_and_never_reuses_other_accounts(tmp_path, monkeypatch):
    from unittest.mock import Mock

    store = ConversationStore(tmp_path)
    first, second = store.create(1)['id'], store.create(1)['id']
    store.append(1, first, 'user', '先看看账号')
    store.append(1, second, 'user', '这次看任务')
    store.create(2)
    initial = store.list(1)
    initial[0]['title'] = '被调用方改过'
    load = Mock(wraps=store.load)
    monkeypatch.setattr(store, 'load', load)
    assert {row['title'] for row in store.list(1)} == {'先看看账号', '这次看任务'}
    load.assert_not_called()
    other = ConversationStore(tmp_path)
    other.append(1, first, 'user', '在另一窗口继续')
    store.list(1)
    load.assert_called_once_with(1, first)
    other.delete(1, second)
    assert [row['id'] for row in store.list(1)] == [first]
    path = store._path(1, first)
    path.write_text('{invalid', encoding='utf-8')
    assert '无法读取' in store.list(1)[0]['title']
    assert store.list(2)[0]['title'] == '新的对话'
    store.delete_account(1)
    assert store.list(1) == []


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


@pytest.mark.parametrize('batch_size,tool_rounds', [(1, 7), (8, 3)])
def test_agent_reserves_tool_free_summary_and_persists_complete_protocol(tmp_path, batch_size, tool_rounds):
    requests = []
    executed = []
    class Provider:
        def complete(self, messages, tools, cancel, delta):
            requests.append((list(messages), list(tools)))
            if tools:
                return Reply('', [ToolCall(f'{len(requests)}-{i}', 'get_status', '{}')
                                  for i in range(batch_size)], '保留的工具推理')
            assert any(message['role'] == 'system' for message in messages)
            assert json.loads(next(message['content'] for message in reversed(messages)
                                   if message['role'] == 'tool'))['result'] == '已查到的资料'
            return Reply('根据已查到的资料，整理如下。', reasoning='保留的收尾推理')
    agent = Agent(Provider(), lambda *args: executed.append(args) or {'ok': True, 'result': '已查到的资料'},
                  [{'type': 'function', 'function': {'name': 'get_status'}}])
    user = {'role': 'user', 'content': '请查询并总结'}
    answer = agent.run([user], Event(), lambda _: None, lambda _: None)
    assert answer == '根据已查到的资料，整理如下。'
    assert len(requests) == tool_rounds + 1 <= 8
    assert len(executed) == batch_size * tool_rounds <= 24
    assert requests[-1][1] == []
    assert not any(message['role'] == 'system' for message in agent.generated)
    store = ConversationStore(tmp_path)
    conversation = store.create(1)['id']
    index = store.append(1, conversation, 'user', user['content'])
    exchange = [user, *agent.generated]
    store.complete(1, conversation, index, answer, exchange)
    assert ConversationStore(tmp_path).context(1, conversation) == exchange


def test_agent_refuses_entire_over_budget_batch_and_still_summarizes(tmp_path):
    sizes = iter([8, 8, 7, 2])
    requests = []
    executed = []
    class Provider:
        def complete(self, messages, tools, cancel, delta):
            requests.append(list(tools))
            if tools:
                return Reply('', [ToolCall(f'{len(requests)}-{i}', 'get_status', '{}') for i in range(next(sizes))])
            denied = [json.loads(message['content']) for message in messages[-3:-1]]
            assert all(result['ok'] is False for result in denied)
            return Reply('查询已停止，现有结果如下。')
    agent = Agent(Provider(), lambda *args: executed.append(args) or {'ok': True},
                  [{'type': 'function', 'function': {'name': 'get_status'}}])
    user = {'role': 'user', 'content': '请查询并总结'}
    answer = agent.run([user], Event(), lambda _: None, lambda _: None)
    assert answer == '查询已停止，现有结果如下。'
    assert len(executed) == 23 and len(requests) == 5
    requested = [call['id'] for message in agent.generated for call in message.get('tool_calls', [])]
    replied = [message['tool_call_id'] for message in agent.generated if message['role'] == 'tool']
    assert requested == replied
    store = ConversationStore(tmp_path)
    conversation = store.create(1)['id']
    index = store.append(1, conversation, 'user', user['content'])
    exchange = [user, *agent.generated]
    store.complete(1, conversation, index, answer, exchange)
    assert ConversationStore(tmp_path).context(1, conversation) == exchange


@pytest.mark.parametrize('last_batch_size', [7, 8])
def test_agent_budget_boundary_preserves_prior_write_result(last_batch_size):
    executed = []
    batches = [[ToolCall(f'{round_no}-{i}', 'get_status', '{}') for i in range(size)]
               for round_no, size in enumerate([8, 8, last_batch_size], 1)]
    prior = ToolCall('1-0', 'start_task', '{"app_id":"daily"}')
    batches[0][0] = prior
    replies = iter([*[Reply('', batch) for batch in batches],
                    Reply('', [prior, ToolCall('late', 'get_status', '{}')]), Reply('根据已有结果整理。')])
    class Provider:
        def complete(self, *args):
            return next(replies)
    agent = Agent(Provider(), lambda name, *args: executed.append(name) or {'ok': True, 'state': 'accepted'},
                  [{'type': 'function', 'function': {'name': name}} for name in ['start_task', 'get_status']])
    if last_batch_size == 8:
        with pytest.raises(ProviderError, match='总结'):
            agent.run([], Event(), lambda _: None, lambda _: None)
    else:
        assert agent.run([], Event(), lambda _: None, lambda _: None) == '根据已有结果整理。'
    write_results = [json.loads(message['content']) for message in agent.generated
                     if message.get('tool_call_id') == prior.id]
    assert write_results == [{'ok': True, 'state': 'accepted'}] * 2
    assert json.loads(agent.generated[-1]['content'] if last_batch_size == 8
                      else agent.generated[-2]['content'])['state'] == 'not_executed'
    assert len(executed) == 16 + last_batch_size and executed.count('start_task') == 1


@pytest.mark.parametrize('last_batch_size', [7, 8])
def test_agent_budget_boundary_rejects_changed_tool_id(last_batch_size):
    executed = []
    batches = [[ToolCall(f'{round_no}-{i}', 'get_status', '{}') for i in range(size)]
               for round_no, size in enumerate([8, 8, last_batch_size], 1)]
    replies = iter([*[Reply('', batch) for batch in batches],
                    Reply('', [ToolCall('1-0', 'get_status', '{"changed":true}'),
                               ToolCall('late', 'get_status', '{}')]), Reply('整理完成。')])
    class Provider:
        def complete(self, *args):
            return next(replies)
    agent = Agent(Provider(), lambda *args: executed.append(args) or {'ok': True},
                  [{'type': 'function', 'function': {'name': 'get_status'}}])
    with pytest.raises(ProviderError, match='不一致的工具编号'):
        agent.run([], Event(), lambda _: None, lambda _: None)
    assert len(executed) == 16 + last_batch_size


def test_agent_does_not_execute_tools_returned_during_final_summary():
    executed = []
    class Provider:
        def __init__(self):
            self.requests = 0

        def complete(self, messages, tools, cancel, delta):
            self.requests += 1
            if self.requests == 8:
                assert tools == []
            return Reply('', [ToolCall(str(self.requests), 'get_status', '{}')])
    provider = Provider()
    agent = Agent(provider, lambda *args: executed.append(args) or {'ok': True},
                  [{'type': 'function', 'function': {'name': 'get_status'}}])
    with pytest.raises(ProviderError, match='总结|收尾'):
        agent.run([], Event(), lambda _: None, lambda _: None)
    assert provider.requests == 8 and len(executed) == 7
    assert agent.generated[-1]['role'] == 'tool'
    assert json.loads(agent.generated[-1]['content'])['ok'] is False


@pytest.mark.parametrize('name,first,second', [
    ('web_search', '{"query":"官方公告","count":2}', '{ "count": 2, "query": "官方公告" }'),
    ('read_web_page', '{"url":"https://example.com","start_line":0}', '{ "start_line":0, "url":"https://example.com" }'),
])
def test_agent_reuses_successful_web_results_with_new_ids_and_keeps_each_tool_reply(name, first, second):
    executed = []
    replies = iter([Reply('', [ToolCall('first', name, first), ToolCall('second', name, second)]), Reply('已整理。')])
    class Provider:
        def complete(self, *args):
            return next(replies)
    agent = Agent(Provider(), lambda *args: executed.append(args) or {'ok': True, 'content': '原始网页资料'},
                  [{'type': 'function', 'function': {'name': name}}])
    assert agent.run([], Event(), lambda _: None, lambda _: None) == '已整理。'
    assert len(executed) == 1
    tools = [message for message in agent.generated if message['role'] == 'tool']
    assert [message['tool_call_id'] for message in tools] == ['first', 'second']
    assert tools[0]['content'] == tools[1]['content']


@pytest.mark.parametrize('name', ['web_search', 'read_web_page'])
def test_agent_retries_failed_web_result_but_reuses_later_success(name):
    executed = []
    replies = iter([Reply('', [ToolCall(str(i), name, '{}') for i in range(3)]), Reply('重查后成功。')])
    class Provider:
        def complete(self, *args):
            return next(replies)
    def execute(*args):
        executed.append(args)
        return {'ok': len(executed) > 1, 'content': '第二次成功' if len(executed) > 1 else '暂时不可用'}
    agent = Agent(Provider(), execute, [{'type': 'function', 'function': {'name': name}}])
    assert agent.run([], Event(), lambda _: None, lambda _: None) == '重查后成功。'
    assert len(executed) == 2
    results = [json.loads(message['content']) for message in agent.generated if message['role'] == 'tool']
    assert [result['ok'] for result in results] == [False, True, True]


def test_agent_web_cache_is_scoped_to_one_run_and_different_arguments_remain_fresh():
    executed = []
    replies = iter([Reply('', [ToolCall(str(i), 'web_search', json.dumps({'query': query}))
                              for i, query in enumerate(['甲', '乙', '甲'])]), Reply('完成。')] * 2)
    class Provider:
        def complete(self, *args):
            return next(replies)
    agent = Agent(Provider(), lambda name, arguments, cancel: executed.append(arguments['query']) or {'ok': True},
                  [{'type': 'function', 'function': {'name': 'web_search'}}])
    for _ in range(2):
        assert agent.run([], Event(), lambda _: None, lambda _: None) == '完成。'
    assert executed == ['甲', '乙', '甲', '乙']


@pytest.mark.parametrize('name', ['get_account_state', 'query_tasks', 'search_memories'])
def test_agent_does_not_cache_dynamic_reads_with_new_ids(name):
    executed = []
    replies = iter([Reply('', [ToolCall(str(i), name, '{}') for i in range(2)]), Reply('状态已更新。')])
    class Provider:
        def complete(self, *args):
            return next(replies)
    agent = Agent(Provider(), lambda *args: executed.append(args) or {'ok': True, 'revision': len(executed)},
                  [{'type': 'function', 'function': {'name': name}}])
    assert agent.run([], Event(), lambda _: None, lambda _: None) == '状态已更新。'
    assert len(executed) == 2


def test_agent_cancellation_prevents_reusing_cached_web_result():
    cancelled = Event()
    executed = []
    class Provider:
        def __init__(self):
            self.requests = 0

        def complete(self, *args):
            self.requests += 1
            if self.requests == 2:
                cancelled.set()
            return Reply('', [ToolCall(str(self.requests), 'web_search', '{"query":"公告"}')])
    agent = Agent(Provider(), lambda *args: executed.append(args) or {'ok': True},
                  [{'type': 'function', 'function': {'name': 'web_search'}}])
    with pytest.raises(Cancelled):
        agent.run([], cancelled, lambda _: None, lambda _: None)
    assert len(executed) == 1


def test_agent_cached_web_requests_still_consume_tool_budget():
    executed = []
    class Provider:
        def __init__(self):
            self.requests = 0

        def complete(self, messages, tools, cancel, delta):
            self.requests += 1
            if not tools:
                return Reply('相同搜索已有结果，不再重复请求。')
            return Reply('', [ToolCall(f'{self.requests}-{i}', 'web_search', '{"query":"公告"}') for i in range(8)])
    provider = Provider()
    agent = Agent(provider, lambda *args: executed.append(args) or {'ok': True},
                  [{'type': 'function', 'function': {'name': 'web_search'}}])
    assert agent.run([], Event(), lambda _: None, lambda _: None) == '相同搜索已有结果，不再重复请求。'
    assert len(executed) == 1 and provider.requests == 4
    assert sum(message['role'] == 'tool' for message in agent.generated) == 24


def test_agent_final_summary_disables_tools_in_real_provider_http_payload():
    bodies = []
    def post(url, **kwargs):
        body = kwargs['json']
        bodies.append(body)
        if len(bodies) < 8:
            return Response([
                chunk({'tool_calls': [{'index': 0, 'id': f'call-{len(bodies)}', 'type': 'function',
                                       'function': {'name': 'get_status', 'arguments': '{}'}}]}),
                chunk(finish='tool_calls'), b'[DONE]',
            ])
        return Response([chunk({'content': '仅据已有结果总结。'}), chunk(finish='stop'), b'[DONE]'])
    agent = Agent(DeepSeekProvider('offline-key', 'v4', 'high', post=post), lambda *args: {'ok': True},
                  [{'type': 'function', 'function': {'name': 'get_status'}}])
    assert agent.run([], Event(), lambda _: None, lambda _: None) == '仅据已有结果总结。'
    assert len(bodies) == 8
    assert all('tools' in body for body in bodies[:7])
    assert 'tools' not in bodies[-1]
    assert bodies[-1]['messages'][-1]['role'] == 'system'


def test_agent_cancellation_after_tool_budget_prevents_summary_request():
    cancelled = Event()
    executed = []
    class Provider:
        def __init__(self):
            self.requests = 0

        def complete(self, *args):
            self.requests += 1
            return Reply('', [ToolCall(f'{self.requests}-{i}', 'get_status', '{}') for i in range(8)])
    def execute(*args):
        executed.append(args)
        if len(executed) == 24:
            cancelled.set()
        return {'ok': True}
    provider = Provider()
    agent = Agent(provider, execute, [{'type': 'function', 'function': {'name': 'get_status'}}])
    with pytest.raises(Cancelled):
        agent.run([], cancelled, lambda _: None, lambda _: None)
    assert provider.requests == 3 and len(executed) == 24
