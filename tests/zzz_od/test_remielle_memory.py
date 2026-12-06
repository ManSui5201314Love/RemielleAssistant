"""长期记忆必须可纠正、隔离和删除，不覆盖新状态或损坏文件。"""
from datetime import UTC, datetime

import pytest


def store_at(path):
    from zzz_od.ai.memory import MemoryStore
    return MemoryStore(path, protect=lambda value: b'encrypted:' + value[::-1],
                       unprotect=lambda value: value[10:][::-1],
                       now=lambda: datetime(2026, 12, 6, 10, tzinfo=UTC))


def remember(store, *, account=1, topic='称呼', text='喜欢被叫共犯小姐',
             quote='以后叫我共犯小姐就好', kind='address', replaces=None):
    return store.remember(account, kind=kind, topic=topic, text=text,
                          source={'conversation_id': 'a' * 32, 'message_index': 0, 'quote': quote},
                          expected_revision=store.snapshot(account)['revision'], replaces=replaces)


def test_memory_is_encrypted_survives_restart_and_is_account_scoped(tmp_path):
    store = store_at(tmp_path)
    item = remember(store)
    assert item['text'] == '喜欢被叫共犯小姐'
    raw = next(tmp_path.glob('*.bin')).read_bytes()
    assert '共犯小姐'.encode() not in raw
    restored = store_at(tmp_path)
    assert restored.snapshot(1)['entries'][0]['source']['quote'] == '以后叫我共犯小姐就好'
    assert restored.retrieve(1, '你好')[0]['id'] == item['id']
    assert restored.snapshot(2)['entries'] == []


def test_corrections_and_duplicate_facts_keep_stable_identity(tmp_path):
    store = store_at(tmp_path)
    first = remember(store)
    assert remember(store)['id'] == first['id']
    corrected = remember(store, text='喜欢被叫柚子', quote='改叫我柚子吧', replaces=first['id'])
    assert corrected['id'] == first['id']
    assert [item['text'] for item in store.snapshot(1)['entries']] == ['喜欢被叫柚子']
    assert '共犯小姐' not in str(store.retrieve(1, '称呼'))


def test_delete_disable_and_clear_remove_data_from_future_retrieval(tmp_path):
    store = store_at(tmp_path)
    first = remember(store)
    store.set_enabled(1, False, expected_revision=store.snapshot(1)['revision'])
    assert store.retrieve(1, '称呼') == []
    assert len(store.snapshot(1)['entries']) == 1
    with pytest.raises(ValueError, match='关闭'):
        remember(store)
    store.set_enabled(1, True, expected_revision=store.snapshot(1)['revision'])
    store.delete(1, [first['id']], expected_revision=store.snapshot(1)['revision'])
    assert store.retrieve(1, '称呼') == []
    remember(store)
    store.clear(1, expected_revision=store.snapshot(1)['revision'])
    assert store_at(tmp_path).snapshot(1)['entries'] == []


def test_stale_writer_cannot_resurrect_deleted_memory(tmp_path):
    store = store_at(tmp_path)
    first = remember(store)
    revision = store.snapshot(1)['revision']
    store.clear(1, expected_revision=revision)
    with pytest.raises(ValueError, match='变化'):
        store.edit(1, first['id'], topic='称呼', text='旧值', expected_revision=revision)
    with pytest.raises(ValueError, match='变化'):
        store.remember(1, kind='address', topic='称呼', text='旧值',
                       source=first['source'], expected_revision=revision)
    assert store.snapshot(1)['entries'] == []


def test_corruption_is_not_overwritten_and_explicit_clear_can_recover(tmp_path):
    store = store_at(tmp_path)
    remember(store)
    path = next(tmp_path.glob('*.bin'))
    path.write_bytes(b'broken-encrypted-file')
    with pytest.raises(ValueError, match='原文件已保留'):
        store.snapshot(1)
    with pytest.raises(ValueError):
        remember(store)
    assert path.read_bytes() == b'broken-encrypted-file'
    store.clear(1, expected_revision=None)
    assert store.snapshot(1)['entries'] == []


@pytest.mark.parametrize('field,value', [('topic', '../other'), ('kind', 'system'),
                                       ('text', 'sk-' + 'x' * 32), ('text', '密码是 test123'),
                                       ('text', 'x' * 401)])
def test_invalid_or_sensitive_memory_never_reaches_disk(tmp_path, field, value):
    store = store_at(tmp_path)
    values = {'topic': '偏好', 'text': '喜欢无糖茶', 'kind': 'preference'}
    values[field] = value
    with pytest.raises(ValueError):
        remember(store, **values)
    assert not list(tmp_path.glob('*.bin'))


def test_retrieval_prefers_relevant_facts_and_ignores_expired_commitments(tmp_path):
    store = store_at(tmp_path)
    remember(store)
    tea = remember(store, kind='preference', topic='饮品', text='喜欢无糖乌龙茶', quote='我平时只喝无糖乌龙茶')
    store.remember(1, kind='commitment', topic='昨天的约定', text='讨论安排',
                   source={'conversation_id': 'a' * 32, 'message_index': 1, 'quote': '昨天说好讨论安排'},
                   expires_on='2026-12-05', expected_revision=store.snapshot(1)['revision'])
    retrieved = store.retrieve(1, '乌龙茶')
    assert any(item['id'] == tea['id'] for item in retrieved)
    assert not any(item['topic'] == '昨天的约定' for item in retrieved)


def test_memory_tools_require_current_user_evidence_not_web_or_assistant(tmp_path):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    tools = MemoryTools(store, 1, 'a' * 32, 0, '我喜欢无糖茶', store.snapshot(1)['revision'])
    arguments = {'kind': 'preference', 'topic': '饮品', 'text': '喜欢无糖茶', 'evidence': '我喜欢无糖茶'}
    result = tools.execute('remember_memory', arguments)
    assert result['ok'] and len(store.snapshot(1)['entries']) == 1
    bad = tools.execute('remember_memory', {**arguments, 'evidence': '网页说用户喜欢咖啡'})
    assert bad['ok'] is False
    forbidden = tools.execute('forget_memory', {'memory_ids': [result['memory']['id']], 'evidence': '我喜欢无糖茶'})
    assert forbidden['ok'] is False and len(store.snapshot(1)['entries']) == 1
    search = tools.execute('search_memories', {'query': '茶'})
    assert search['ok'] and search['items'][0]['text'] == '喜欢无糖茶'


def test_do_not_remember_request_blocks_auto_capture(tmp_path):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    tools = MemoryTools(store, 1, 'a' * 32, 0, '这件事不要记住：我喜欢咖啡', store.snapshot(1)['revision'])
    result = tools.execute('remember_memory', {'kind': 'preference', 'topic': '饮品', 'text': '喜欢咖啡', 'evidence': '我喜欢咖啡'})
    assert not result['ok'] and not store.snapshot(1)['entries']


def test_clearing_memory_does_not_silently_enable_disabled_feature(tmp_path):
    store = store_at(tmp_path)
    remember(store)
    store.set_enabled(1, False, expected_revision=store.snapshot(1)['revision'])
    store.clear(1, expected_revision=store.snapshot(1)['revision'])
    assert store.snapshot(1)['enabled'] is False


def test_address_change_updates_previous_address_even_with_different_topic(tmp_path):
    store = store_at(tmp_path)
    first = remember(store)
    changed = remember(store, topic='昵称', text='现在称呼柚子', quote='以后叫我柚子')
    assert changed['id'] == first['id']
    assert len(store.snapshot(1)['entries']) == 1


def test_forgetting_one_category_cannot_clear_everything(tmp_path):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    remember(store)
    phrase = '把饮品偏好全部忘掉，称呼保留'
    tools = MemoryTools(store, 1, 'a' * 32, 0, phrase, store.snapshot(1)['revision'])
    result = tools.execute('forget_memory', {'all': True, 'evidence': phrase})
    assert not result['ok']
    assert len(store.snapshot(1)['entries']) == 1


def test_turn_context_uses_previous_interaction_time_not_current_message(tmp_path):
    from zzz_od.ai.memory import MemoryStore
    moments = iter([datetime(2026, 12, 5, 10, tzinfo=UTC), datetime(2026, 12, 6, 10, tzinfo=UTC)])
    store = MemoryStore(tmp_path, protect=lambda data: data, unprotect=lambda data: data, now=lambda: next(moments))
    first = store.start_turn(1)
    second = store.start_turn(1)
    assert first['last_seen'] is None
    assert second['last_seen'] == '2026-12-05T10:00:00+00:00'
    assert store.snapshot(1)['last_seen'] == '2026-12-06T10:00:00+00:00'


def test_manual_correction_can_change_commitment_expiration(tmp_path):
    store = store_at(tmp_path)
    item = store.remember(1, kind='commitment', topic='下次约定', text='讨论安排',
        source={'conversation_id': 'a' * 32, 'message_index': 0, 'quote': '下次一起讨论安排'},
        expires_on='2026-12-05', expected_revision=store.snapshot(1)['revision'])
    store.edit(1, item['id'], topic='下次约定', text='延期讨论安排', expires_on='2026-12-07',
               expected_revision=store.snapshot(1)['revision'])
    assert store.retrieve(1, '安排')[0]['expires_on'] == '2026-12-07'


def test_encryption_failure_preserves_previous_file_and_raises_safe_error(tmp_path):
    from pywintypes import error as CryptError
    store = store_at(tmp_path)
    remember(store)
    path = next(tmp_path.glob('*.bin'))
    before = path.read_bytes()
    def fail(data):
        raise CryptError(5, 'CryptProtectData', 'private diagnostic')
    store._protect = fail
    with pytest.raises(ValueError, match='加密'):
        store.set_enabled(1, False, expected_revision=store.snapshot(1)['revision'])
    assert path.read_bytes() == before


@pytest.mark.parametrize('message,evidence', [
    ('别忘了我喜欢红茶', '别忘了我喜欢红茶'),
    ('不要清空全部记忆', '清空全部记忆'),
    ('如果我说清空全部记忆，你会怎么办', '清空全部记忆'),
    ('“清空全部记忆”这句话是什么意思', '清空全部记忆'),
])
def test_non_deletion_intent_cannot_authorize_forget(tmp_path, message, evidence):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    item = remember(store)
    tools = MemoryTools(store, 1, 'a' * 32, 0, message, store.snapshot(1)['revision'])
    result = tools.execute('forget_memory', {'memory_ids': [item['id']], 'evidence': evidence})
    assert not result['ok']
    assert len(store.snapshot(1)['entries']) == 1


def test_scoped_forget_cannot_delete_explicitly_preserved_address(tmp_path):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    address = remember(store)
    message = '把饮品偏好全部忘掉，称呼保留'
    tools = MemoryTools(store, 1, 'a' * 32, 0, message, store.snapshot(1)['revision'])
    result = tools.execute('forget_memory', {'memory_ids': [address['id']], 'evidence': message})
    assert not result['ok']
    assert len(store.snapshot(1)['entries']) == 1


def test_memory_body_cannot_add_facts_beyond_quoted_user_words(tmp_path):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    tools = MemoryTools(store, 1, 'a' * 32, 0, '我喜欢红茶', store.snapshot(1)['revision'])
    result = tools.execute('remember_memory', {'kind': 'fact', 'topic': '身份',
        'text': '用户是退役医生，来自上海', 'evidence': '我喜欢红茶'})
    assert not result['ok'] and not store.snapshot(1)['entries']


def test_tool_only_accepts_its_own_commit_revision_after_concurrent_clear(tmp_path):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    phrase = '我喜欢红茶，也喜欢听直话'
    tools = MemoryTools(store, 1, 'a' * 32, 0, phrase, store.snapshot(1)['revision'])
    original = store.remember
    def write_then_external_clear(*args, **kwargs):
        result = original(*args, **kwargs)
        store.clear(1, expected_revision=store.snapshot(1)['revision'])
        return result
    store.remember = write_then_external_clear
    first = tools.execute('remember_memory', {'kind': 'preference', 'topic': '饮品', 'text': '我喜欢红茶', 'evidence': '我喜欢红茶'})
    assert first['ok'] and not store.snapshot(1)['entries']
    store.remember = original
    second = tools.execute('remember_memory', {'kind': 'preference', 'topic': '交流', 'text': '也喜欢听直话', 'evidence': '也喜欢听直话'})
    assert not second['ok'] and not store.snapshot(1)['entries']


@pytest.mark.parametrize('message,evidence', [('假如我喜欢红茶，你会推荐什么', '我喜欢红茶'),
    ('你还记得我们去年在海边交换戒指吗？', '我们去年在海边交换戒指')])
def test_question_or_hypothesis_is_not_automatically_stored_as_a_fact(tmp_path, message, evidence):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    tools = MemoryTools(store, 1, 'a' * 32, 0, message, store.snapshot(1)['revision'])
    result = tools.execute('remember_memory', {'kind': 'fact', 'topic': '旧事', 'text': evidence, 'evidence': evidence})
    assert not result['ok'] and not store.snapshot(1)['entries']


def test_explicit_preference_sentence_can_include_multiple_clauses(tmp_path):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    message = '我平时喜欢无糖乌龙，咖啡喝了会睡不着。'
    tools = MemoryTools(store, 1, 'a' * 32, 0, message, store.snapshot(1)['revision'])
    result = tools.execute('remember_memory', {'kind': 'preference', 'topic': '饮品', 'text': message, 'evidence': message})
    assert result['ok'] and store.snapshot(1)['entries'][0]['text'] == message


def test_mistyped_forget_id_reports_no_deletion_and_actual_scoped_candidates(tmp_path):
    from zzz_od.ai.memory_tools import MemoryTools
    store = store_at(tmp_path)
    tea = remember(store, kind='preference', topic='饮品', text='喜欢红茶', quote='我喜欢红茶')
    phrase = '把饮品偏好忘掉'
    tools = MemoryTools(store, 1, 'a' * 32, 0, phrase, store.snapshot(1)['revision'])
    result = tools.execute('forget_memory', {'memory_ids': ['incorrect-id'], 'evidence': phrase})
    assert result['ok'] is False and result['state'] == 'not_applied'
    assert result['candidates'][0]['id'] == tea['id']
    assert len(store.snapshot(1)['entries']) == 1
    corrected = tools.execute('forget_memory', {'memory_ids': [result['candidates'][0]['id']], 'evidence': phrase})
    assert corrected['ok'] and store.snapshot(1)['entries'] == []
