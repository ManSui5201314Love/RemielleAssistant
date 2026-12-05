"""交互讲解的结构、体积与历史兼容；图示没有业务操作能力。"""
from copy import deepcopy

import pytest

from zzz_od.ai.diagram_tools import parse_diagram, validate_diagrams
from zzz_od.ai.storage import ConversationStore


def diagram(kind='flow'):
    return {'kind': kind, 'title': '每日流程怎么衔接', 'basis': '演示说明，不是实际运行状态', 'items': [
        {'label': '检查配置', 'detail': '先核对当前账号需要执行的任务。'},
        {'label': '提交任务', 'detail': '交给现有调度器；已受理仍要等待执行结果。'}]}


@pytest.mark.parametrize('kind', ['flow', 'team'])
def test_parse_diagram_keeps_only_bounded_plain_data_and_copies_input(kind):
    raw = diagram(kind)
    parsed = parse_diagram(raw)
    assert parsed == raw
    raw['items'][0]['label'] = 'changed'
    assert parsed['items'][0]['label'] == '检查配置'
    validate_diagrams([{**parsed, 'id': 'a' * 32}])


@pytest.mark.parametrize('change', [
    {'kind': 'html'}, {'script': 'execute()'}, {'title': ''}, {'title': '长' * 81},
    {'basis': None}, {'items': []}, {'items': [{'label': '单个', 'detail': '无结构'}]},
    {'items': [{'label': '队员', 'detail': '分工', 'action': 'start_task'}] * 3},
    {'items': [{'label': '步骤', 'detail': '说明'}] * 9},
    {'items': [{'label': '步骤', 'detail': '长' * 1201}] * 2},
    {'kind': 'team', 'items': [{'label': '队员', 'detail': '分工'}] * 4},
])
def test_invalid_diagram_cannot_render_or_enter_history(change):
    raw = {**diagram(), **change}
    with pytest.raises(ValueError):
        parse_diagram(raw)
    with pytest.raises(ValueError):
        validate_diagrams([{**raw, 'id': 'a' * 32}])


def test_diagrams_round_trip_complete_interrupted_and_legacy_history(tmp_path):
    store = ConversationStore(tmp_path, protect=lambda data: data, unprotect=lambda data: data)
    chat = store.create(1)
    index, _ = store.begin(1, chat['id'], '讲解流程')
    diagrams = [{**diagram(), 'id': 'a' * 32}]
    exchange = [{'role': 'user', 'content': '讲解流程'},
                {'role': 'assistant', 'content': '点选步骤查看。', 'reasoning_content': ''}]
    store.complete(1, chat['id'], index, '点选步骤查看。', exchange, diagrams=diagrams)
    store.append(1, chat['id'], 'assistant', '这段回复中断了。', 'cancelled', diagrams=diagrams)
    store.append(1, chat['id'], 'assistant', '旧格式没有图示。')
    restored = store.load(1, chat['id'])['messages']
    assert restored[1]['diagrams'] == restored[2]['diagrams'] == diagrams
    assert 'diagrams' not in restored[3]
    damaged = deepcopy(diagrams) * 4
    before = store._path(1, chat['id']).read_bytes()
    with pytest.raises(ValueError):
        store.append(1, chat['id'], 'assistant', 'bad', diagrams=damaged)
    assert store._path(1, chat['id']).read_bytes() == before
