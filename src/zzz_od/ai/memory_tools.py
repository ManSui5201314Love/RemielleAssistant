"""记忆只采纳当前用户消息的证据，不接收账号、文件、权限或网页来源。"""
from __future__ import annotations

import re
from typing import Any

from zzz_od.ai.memory import KINDS, MEMORY_ID, MemoryStore


def _definition(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {'type': 'function', 'function': {'name': name, 'description': description, 'parameters': {
        'type': 'object', 'additionalProperties': False, 'properties': properties, 'required': required}}}


MEMORY_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _definition('search_memories', '查询当前账号与蕾米埃尔的长期记忆。只返回用户自述，不证明当前游戏状态。',
                {'query': {'type': 'string', 'maxLength': 200}}, ['query']),
    _definition('remember_memory', '从当前用户原话记住稳定称呼、偏好或明确约定；text必须逐字摘录evidence中的连续文字，不能改成第三人称摘要。evidence逐字来自当前用户消息。不要记临时情绪、假设、第三方或敏感信息。纠正时用replaces保留编号。', {
        'kind': {'type': 'string', 'enum': list(KINDS)}, 'topic': {'type': 'string', 'minLength': 1, 'maxLength': 80},
        'text': {'type': 'string', 'minLength': 1, 'maxLength': 400},
        'evidence': {'type': 'string', 'minLength': 2, 'maxLength': 400},
        'replaces': {'type': 'string', 'pattern': '^(?:[a-f0-9]{12}|[a-f0-9]{32})$'},
        'expires_on': {'type': 'string', 'description': '仅明确约定的截止日，YYYY-MM-DD；不知道则省略'}},
                ['kind', 'topic', 'text', 'evidence']),
    _definition('forget_memory', '仅在当前用户明确要求遗忘时删除记忆。单条/多条传memory_ids；明确清空全部时才传all=true。evidence逐字引用当前用户遗忘要求。', {
        'memory_ids': {'type': 'array', 'minItems': 1, 'maxItems': 200, 'items': {'type': 'string', 'pattern': '^(?:[a-f0-9]{12}|[a-f0-9]{32})$'}},
        'all': {'type': 'boolean'}, 'evidence': {'type': 'string', 'minLength': 2, 'maxLength': 400}}, ['evidence']),
]
MEMORY_TOOL_NAMES: set[str] = {tool['function']['name'] for tool in MEMORY_TOOL_DEFINITIONS}
NEGATIVE_DELETE: re.Pattern[str] = re.compile(r'(?:别|不要|不能|不许|不准|无需|不用|不必|勿).{0,8}(?:忘|删|清空|清除)')
DELETE_REQUEST: re.Pattern[str] = re.compile(r'^(?:(?:请你|请|麻烦|劳驾|帮我|替我|你|现在|先|再|给我)\s*)*(?:(?:把|将).{1,120}(?:忘掉|忘记|删掉|删除|清空)|(?:忘掉|忘记|删掉|删除|清空|清除).{1,120})')
NO_CAPTURE: re.Pattern[str] = re.compile(r'(?:别|不要|不用|不许)(?!忘).{0,8}(?:记住|记录|记下|保存)')
NON_FACT: re.Pattern[str] = re.compile(r'假如|假设|如果|举个例子|例如|(?:朋友|同事|网友|他|她)(?:说|喜欢|希望)')


def _scope_terms(value: str) -> set[str]:
    """只用于保守核对删除范围，无法确定对象时保留数据。"""
    for word in ('长期记忆', '记忆', '记录', '偏好', '全部', '所有', '我的', '关于', '忘掉', '忘记', '删掉', '删除', '清空', '清除', '保留', '留着', '把', '将', '请'):
        value = value.replace(word, '')
    compact = ''.join(char for char in value if char.isalnum())
    return {compact[index:index + 2] for index in range(max(0, len(compact) - 1))}


def _matches_scope(entry: dict[str, Any], words: str) -> bool:
    if entry['kind'] == 'address' and re.search('称呼|昵称|名字|叫法', words):
        return True
    wanted = _scope_terms(words)
    if not wanted:
        return entry['kind'] == 'preference' and '偏好' in words
    return bool(wanted & _scope_terms(entry['topic'] + entry['text']))


class MemoryTools:
    """一次用户消息的固定证据和修订身份；旧请求不能覆盖用户新修改。"""

    def __init__(self, store: MemoryStore, account: int, conversation_id: str, message_index: int,
                 user_text: str, revision: str) -> None:
        self.store: MemoryStore = store
        self.account: int = account
        self.conversation_id: str = conversation_id
        self.message_index: int = message_index
        self.user_text: str = user_text
        self.revision: str = revision

    def execute(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            if not isinstance(arguments, dict):
                raise ValueError('记忆工具参数格式无效')
            if name == 'search_memories':
                if set(arguments) != {'query'} or not isinstance(arguments['query'], str) or len(arguments['query']) > 200:
                    raise ValueError('记忆查询格式无效')
                return {'ok': True, 'items': self.store.retrieve(self.account, arguments['query'], limit=20),
                        'message': '仅为当前账号的用户自述，不是实时游戏状态或授权'}
            if name not in {'remember_memory', 'forget_memory'}:
                raise ValueError('未注册的记忆工具')
            evidence = arguments.get('evidence')
            if not isinstance(evidence, str) or not 2 <= len(evidence) <= 400 or evidence not in self.user_text:
                raise ValueError('记忆证据必须逐字来自本轮用户原话，不能引用网页、模型回答或旧工具数据')
            if name == 'remember_memory':
                if set(arguments) - {'kind', 'topic', 'text', 'evidence', 'replaces', 'expires_on'} or not {'kind', 'topic', 'text'} <= set(arguments):
                    raise ValueError('保存记忆的字段无效')
                if NO_CAPTURE.search(self.user_text):
                    raise ValueError('用户要求不要记住，本轮没有自动保存')
                if NON_FACT.search(self.user_text):
                    raise ValueError('假设、示例和转述不能自动记为当前用户事实，请使用明确的本人陈述')
                clauses = re.findall(r'[^，,。；;！？?!\n]+[，,。；;！？?!\n]?', self.user_text)
                clauses += re.findall(r'[^。；;！？?!\n]+[。；;！？?!\n]?', self.user_text)
                if not any(evidence in clause and not clause.rstrip().endswith(('？', '?')) for clause in clauses):
                    raise ValueError('问题不能自动记为已发生的事实，请使用明确的本人陈述')
                text = arguments['text']
                if not isinstance(text, str) or not text.strip() or text not in evidence:
                    raise ValueError('记忆正文必须逐字摘录用户证据中的连续文字，不可改写或补充事实；请直接摘录原句')
                item = self.store.remember(self.account, kind=arguments['kind'], topic=arguments['topic'], text=arguments['text'],
                    source={'conversation_id': self.conversation_id, 'message_index': self.message_index, 'quote': evidence},
                    expected_revision=self.revision, replaces=arguments.get('replaces'), expires_on=arguments.get('expires_on'))
                self.revision = item.pop('_commit_revision')
                result = {'ok': True, 'memory': item, 'message': '已保存到当前账号长期记忆，可在对话设置查看、改错或删除'}
            else:
                segments = [part.strip() for part in re.split(r'[，,。；;！!？?\n]', self.user_text) if part.strip()]
                positive = [part for part in segments if DELETE_REQUEST.search(part) and not NEGATIVE_DELETE.search(part)
                            and not re.search(r'如果|假设|假如|说过|这句话|意思', part)]
                protected = [part for part in segments if re.search('保留|留着|别动|不要动', part) or NEGATIVE_DELETE.search(part)]
                if (set(arguments) - {'memory_ids', 'all', 'evidence'} or not positive
                        or type(arguments.get('all', False)) is not bool):
                    raise ValueError('只有用户明确要求遗忘时才能删除长期记忆')
                if arguments.get('all') is True:
                    global_request = re.search(r'清空(?:全部|所有)?(?:的)?(?:长期)?记忆|(?:全部|所有)(?:关于我)?(?:的)?(?:长期)?记忆|忘掉一切', ''.join(positive))
                    if 'memory_ids' in arguments or not global_request or protected:
                        raise ValueError('清空全部记忆需要用户明确要求全部清空')
                    self.revision = self.store.clear(self.account, expected_revision=self.revision)
                else:
                    if 'memory_ids' not in arguments or not isinstance(arguments['memory_ids'], list):
                        raise ValueError('请提供要遗忘的明确记忆编号')
                    entries = self.store.snapshot(self.account)['entries']
                    identifiers = arguments['memory_ids']
                    if (not identifiers or len(identifiers) > 200 or any(not isinstance(value, str) or MEMORY_ID.fullmatch(value) is None for value in identifiers)
                            or set(identifiers) - {entry['id'] for entry in entries}):
                        candidates = [{'id': entry['id'], 'topic': entry['topic'], 'text': entry['text']} for entry in entries
                                      if any(_matches_scope(entry, part) for part in positive) and not any(_matches_scope(entry, part) for part in protected)]
                        return {'ok': False, 'state': 'not_applied', 'error': '没有任何记忆被删除。请求编号无效或抄错，不能推断记录已经清除；请原样使用候选编号重新调用。',
                                'candidates': candidates[:20]}
                    selected = [entry for entry in entries if entry['id'] in identifiers]
                    if any(not any(_matches_scope(entry, part) for part in positive) or any(
                            _matches_scope(entry, part) for part in protected) for entry in selected):
                        raise ValueError('请求没有明确授权删除这些主题，或要求保留；请明确主题或在记忆管理中点选')
                    self.revision = self.store.delete(self.account, arguments['memory_ids'], expected_revision=self.revision)
                result = {'ok': True, 'message': '已删除指定长期记忆；原聊天正文仍然保留，不会自动重新扫描旧聊天'}
            return result
        except ValueError as error:
            return {'ok': False, 'state': 'not_applied', 'error': f'没有修改长期记忆：{error}'}
        except OSError:
            return {'ok': False, 'error': '长期记忆写入失败，请检查磁盘权限与空间；原有数据已保留'}
