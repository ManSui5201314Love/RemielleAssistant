"""生成组件属于原会话文件，状态更新不能影响加密续接或旧历史。"""
import json

import pytest

from zzz_od.ai.generative_ui.tools import UIStateManager
from zzz_od.ai.storage import ConversationStore


def document():
    manager = UIStateManager('a' * 32)
    manager.append_text('之前的文字。')
    manager.add({'schema_version': 1, 'layout': 'vertical', 'components': [{
        'component_id': 'roles', 'type': 'tabs', 'title': '分工', 'props': {'items': [
            {'id': 'a', 'label': '击破', 'content': '说明 A'}, {'id': 'b', 'label': '支援', 'content': '说明 B'}]}}]})
    manager.append_text('最终结论。')
    return manager.document()


def test_ui_history_and_state_roundtrip_without_changing_provider_protocol(tmp_path):
    store = ConversationStore(tmp_path, protect=lambda value: value, unprotect=lambda value: value)
    chat = store.create(1)['id']
    index, _ = store.begin(1, chat, '讲解')
    exchange = [{'role': 'user', 'content': '讲解'}, {'role': 'assistant', 'content': '最终结论。', 'reasoning_content': 'not-visible'}]
    assert 'ui' in __import__('inspect').signature(store.complete).parameters, '会话存储尚未支持生成组件'
    store.complete(1, chat, index, '最终结论。', exchange, ui=document())
    encrypted = store.load(1, chat)['protocol_turns']
    store.update_ui_state(1, chat, 'a' * 32, 'roles', {'selected': 'b'})
    restored = store.load(1, chat)
    assert restored['messages'][-1]['ui']['states']['roles'] == {'selected': 'b'}
    assert restored['protocol_turns'] == encrypted
    assert store.context(1, chat)[-1]['reasoning_content'] == 'not-visible'
    assert 'not-visible' not in json.dumps(restored['messages'])
    with pytest.raises(ValueError):
        store.update_ui_state(2, chat, 'a' * 32, 'roles', {'selected': 'a'})
    before = store._path(1, chat).read_bytes()
    with pytest.raises(ValueError):
        store.update_ui_state(1, chat, 'b' * 32, 'roles', {'selected': 'a'})
    assert store._path(1, chat).read_bytes() == before


def test_bad_or_future_ui_does_not_break_reading_rest_of_conversation(tmp_path):
    store = ConversationStore(tmp_path)
    chat = store.create(1)['id']
    store.append(1, chat, 'assistant', '旧版文字')
    raw = store.load(1, chat)
    raw['messages'][0]['ui'] = {'schema_version': 99, 'unrecognized': {'data': [1, 2]}}
    store._path(1, chat).write_text(json.dumps(raw), encoding='utf-8')
    before = store._path(1, chat).read_bytes()
    assert store.load(1, chat)['messages'][0]['content'] == '旧版文字'
    assert store._path(1, chat).read_bytes() == before


@pytest.mark.parametrize('extra_state', [False, True])
def test_new_writes_reject_unknown_ui_metadata_without_overwriting_history(tmp_path, extra_state):
    store = ConversationStore(tmp_path)
    chat = store.create(1)['id']
    raw = document()
    if extra_state:
        raw['states']['not-a-component'] = {'action': 'start_task'}
    else:
        raw['script'] = 'not executable but still not valid protocol'
    before = store._path(1, chat).read_bytes()
    with pytest.raises(ValueError):
        store.append(1, chat, 'assistant', 'bad', ui=raw)
    assert store._path(1, chat).read_bytes() == before
