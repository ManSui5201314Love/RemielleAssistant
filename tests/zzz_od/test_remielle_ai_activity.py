"""工具过程持久化与旧会话兼容，不需要网络或模型密钥。"""
from copy import deepcopy

import pytest

from zzz_od.ai.persona import SYSTEM_RULES, system_prompt
from zzz_od.ai.storage import ConversationStore
from zzz_od.ai.tool_activity import result_summary, validate_steps


def step():
    return {'id': 'r', 'name': 'get_account_state', 'title': '查看账号状态', 'state': 'failed',
            'detail': '读取失败', 'commentary': '我先看看记录。'}


@pytest.mark.parametrize('mutation', [
    lambda value: value.update(name=['unsafe']),
    lambda value: value.update(state={'invalid': True}),
    lambda value: value.update(commentary=['invalid']),
    lambda value: value.update(detail='x' * 501),
    lambda value: value.update(raw_request='不应保存原始请求'),
])
def test_invalid_activity_is_rejected_without_overwriting_history(tmp_path, mutation):
    store = ConversationStore(tmp_path)
    conversation_id = store.create(1)['id']
    store.append(1, conversation_id, 'user', '旧记录')
    before = store.load(1, conversation_id)
    bad = step()
    mutation(bad)
    with pytest.raises(ValueError):
        store.append(1, conversation_id, 'assistant', '不能保存', tool_steps=[bad])
    assert store.load(1, conversation_id) == before


def test_activity_restores_with_cancelled_reply_and_legacy_records(tmp_path):
    store = ConversationStore(tmp_path)
    conversation_id = store.create(1)['id']
    store.append(1, conversation_id, 'user', '旧版没有工具过程')
    store.append(1, conversation_id, 'assistant', '停止前的正文', 'cancelled', tool_steps=[step()])
    restored = ConversationStore(tmp_path).load(1, conversation_id)['messages']
    assert 'tool_steps' not in restored[0]
    assert restored[1]['tool_steps'] == [step()]
    assert restored[1]['state'] == 'cancelled'
    duplicate = deepcopy(step())
    with pytest.raises(ValueError):
        validate_steps([step(), duplicate])
    with pytest.raises(ValueError):
        store.append(1, conversation_id, 'assistant', '错误容器', tool_steps={})


def test_accepted_is_distinct_from_completed_and_errors_are_visible():
    assert result_summary({'ok': True, 'state': 'accepted'})[0] == 'accepted'
    assert result_summary({'ok': False, 'error': '读取失败'}) == ('failed', '读取失败')
    assert result_summary({'ok': False, 'state': 'declined'})[0] == 'declined'


def test_dashboard_activity_survives_history_and_preserves_expired_error():
    value = {**step(), 'name': 'get_miyoushe_dashboard'}
    validate_steps([value])
    assert result_summary({'ok': False, 'state': 'expired', 'error': '请重新扫码'},
                          'get_miyoushe_dashboard') == ('failed', '请重新扫码')


def test_persona_precedes_permissions_without_creating_fictitious_history():
    prompt = system_prompt()
    assert prompt.index('蕾米埃尔·丹') < prompt.index(SYSTEM_RULES)
    assert '不是发生过的历史' in prompt
    assert '不默认用户已经是恋人' in prompt
    assert '原始推理' not in prompt.split('# 原创语气示例')[-1].split('# 程序事实与工具规则')[0]


@pytest.mark.parametrize(('name', 'result', 'expected'), [
    ('list_tasks', {'ok': True, 'items': [{}, {}], 'total': 5}, '2 / 5'),
    ('web_search', {'ok': True, 'results': [{}, {}, {}]}, '3'),
    ('get_miyoushe_notes', {'ok': True, 'energy': {'current': 180, 'maximum': 240}}, '180 / 240'),
    ('get_miyoushe_account', {'ok': True, 'state': 'role_required', 'roles': [{}, {}]}, '选择'),
    ('ask_user_question', {'ok': True, 'state': 'answered', 'answer': '20:30'}, '20:30'),
])
def test_tool_summaries_show_bounded_useful_results(name, result, expected):
    state, text = result_summary(result, name)
    assert state == 'complete'
    assert expected in text
    assert len(text) <= 500
