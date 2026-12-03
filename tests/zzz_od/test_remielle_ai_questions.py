"""模型提问协议和用户答案都必须独立校验。"""
import pytest

from zzz_od.ai.interaction_tools import Question


def data():
    return {'question': '选择时间', 'options': [{'id': 'a', 'label': '早晨'}, {'id': 'b', 'label': '晚上'}]}


@pytest.mark.parametrize('change', [
    {'question': ''}, {'options': []}, {'allow_custom': 1}, {'account': 2},
    {'options': [{'id': 'a', 'label': '早晨'}, {'id': 'a', 'label': '晚上'}]},
    {'options': [{'id': 'a', 'label': '早晨'}, {'id': 'b', 'label': '早晨'}]},
    {'options': [{'id': 'a', 'label': '早晨', 'command': 'bad'}, {'id': 'b', 'label': '晚上'}]},
])
def test_invalid_questions_never_become_pending_requests(change):
    with pytest.raises(ValueError):
        Question.parse({**data(), **change})


def test_custom_answer_is_explicit_and_cannot_override_choice_or_disabled_custom():
    question = Question.parse(data())
    with pytest.raises(ValueError):
        question.answer(None, '')
    with pytest.raises(ValueError):
        question.answer('invented', '')
    with pytest.raises(ValueError):
        question.answer('a', '另一个答案')
    assert question.answer(None, '  下午三点  ')['answer'] == '下午三点'
    with pytest.raises(ValueError):
        Question.parse({**data(), 'allow_custom': False}).answer(None, '下午三点')
