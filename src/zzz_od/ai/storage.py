"""对话配置、加密密钥和按账号隔离的本地会话。"""
from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml

from one_dragon.base.config.yaml_config import YamlConfig
from one_dragon.base.config.yaml_operator import invalidate_cache
from one_dragon.utils.file_lock import file_lock
from one_dragon.utils.local_storage import atomic_write
from one_dragon.utils.local_storage import protect as _protect
from one_dragon.utils.local_storage import unprotect as _unprotect
from zzz_od.ai.diagram_tools import validate_diagrams
from zzz_od.ai.generative_ui.state import validate_state
from zzz_od.ai.generative_ui.tools import validate_document
from zzz_od.ai.generative_ui.validator import bounded, validate_component
from zzz_od.ai.provider import INTENSITIES, MODELS
from zzz_od.ai.task_receipt import ACTIVE, receipt_text, valid_receipt
from zzz_od.ai.tool_activity import validate_steps
from zzz_od.ai.web_tools import validate_sources


class ChatSettings(YamlConfig):
    """仅保存非敏感选项；严格读取，防止坏配置被默认值覆盖。"""

    def __init__(self, path: Path) -> None:
        super().__init__('remielle_ai', is_mock=True)
        self.path: Path = path
        self.model: str = 'v4'
        self.intensity: str = 'high'
        self.web_search: bool = True
        self.auto_approve: bool = False
        self.load_error: str = ''
        try:
            if path.exists():
                data = yaml.safe_load(path.read_text(encoding='utf-8'))
                if (not isinstance(data, dict) or type(data.get('version')) is not int
                        or data['version'] not in {1, 2, 3}
                        or set(data) != ({'version', 'model', 'intensity'}
                                         | ({'web_search'} if data['version'] >= 2 else set())
                                         | ({'auto_approve'} if data['version'] >= 3 else set()))
                        or type(data.get('web_search', True)) is not bool
                        or type(data.get('auto_approve', False)) is not bool):
                    raise ValueError('对话配置格式无效')
                self.validate(data['model'], data['intensity'])
                self.model, self.intensity = data['model'], data['intensity']
                self.web_search = data.get('web_search', True)
                self.auto_approve = data.get('auto_approve', False)
        except (OSError, UnicodeError, ValueError, TypeError, yaml.YAMLError) as error:
            self.load_error = f'对话设置无法读取，原文件已保留：{error}'

    @staticmethod
    def validate(model: str, intensity: str) -> None:
        """仅允许页面实际支持的两个模型和四档程度。"""
        if not isinstance(model, str) or model not in MODELS or not isinstance(intensity, str) or intensity not in INTENSITIES:
            raise ValueError('请选择有效的模型与结使化程度')

    def save(self, model: str, intensity: str, web_search: bool | None = None,
             auto_approve: bool | None = None) -> None:
        """整体保存选项，不把密钥混入 YAML。"""
        self.validate(model, intensity)
        search = self.web_search if web_search is None else web_search
        approval = self.auto_approve if auto_approve is None else auto_approve
        if type(search) is not bool:
            raise ValueError('联网搜索必须为开关值')
        if type(approval) is not bool:
            raise ValueError('自动同意必须为开关值')
        if self.load_error:
            raise ValueError(self.load_error)
        with file_lock(self.path.with_suffix('.lock')):
            atomic_write(self.path, yaml.safe_dump({'version': 3, 'model': model, 'intensity': intensity,
                                                   'web_search': search, 'auto_approve': approval}).encode('utf-8'))
        self.model, self.intensity = model, intensity
        self.web_search = search
        self.auto_approve = approval
        invalidate_cache(str(self.path))


class SecretStore:
    """本地密钥独立加密保存，错误消息不包含原值。"""

    def __init__(self, path: Path, protect: Callable[[bytes], bytes] = _protect,
                 unprotect: Callable[[bytes], bytes] = _unprotect) -> None:
        self.path: Path = path
        self._protect: Callable[[bytes], bytes] = protect
        self._unprotect: Callable[[bytes], bytes] = unprotect

    def save(self, key: str) -> None:
        """先完成加密再替换旧文件，加密失败不破坏原密钥。"""
        if not isinstance(key, str) or not key.strip() or len(key) > 1024 or any(char.isspace() for char in key.strip()):
            raise ValueError('密钥不能为空、过长或含空白字符')
        try:
            encrypted = self._protect(key.strip().encode('utf-8'))
            with file_lock(self.path.with_suffix('.lock')):
                atomic_write(self.path, encrypted)
        except Exception:
            raise ValueError('密钥加密或保存失败，请检查当前 Windows 用户和目录写入权限') from None

    def read(self) -> str:
        """不返回缓存，删除后下一轮对话立即失效。"""
        if not self.path.exists():
            return ''
        try:
            if self.path.stat().st_size > 16_384:
                raise ValueError('密钥文件无效')
            return self._unprotect(self.path.read_bytes()).decode('utf-8')
        except Exception:
            raise ValueError('无法解密本地密钥，请在当前 Windows 用户下重新保存 DeepSeek 密钥') from None

    def delete(self) -> None:
        """删除只影响下一轮模型调用，不清除会话。"""
        with file_lock(self.path.with_suffix('.lock')):
            self.path.unlink(missing_ok=True)


class ConversationStore:
    """每个会话一个文件，读改写使用现有跨进程文件锁。"""

    def __init__(self, root: Path, protect: Callable[[bytes], bytes] = _protect,
                 unprotect: Callable[[bytes], bytes] = _unprotect) -> None:
        self.root: Path = root
        self._titles: dict[Path, tuple[tuple[int, int, int, int], dict[str, str]]] = {}
        self._protect: Callable[[bytes], bytes] = protect
        self._unprotect: Callable[[bytes], bytes] = unprotect

    def _directory(self, account: int) -> Path:
        """不接受外部路径作为账号标识。"""
        if type(account) is not int or account < 0:
            raise ValueError('会话账号编号无效')
        return self.root / f'{account:02d}'

    def _path(self, account: int, conversation_id: str) -> Path:
        if not isinstance(conversation_id, str) or re.fullmatch('[a-f0-9]{32}', conversation_id) is None:
            raise ValueError('会话编号无效')
        return self._directory(account) / f'{conversation_id}.json'

    def create(self, account: int) -> dict[str, Any]:
        """创建独立会话，不覆盖已有历史。"""
        value = {'version': 1, 'id': uuid4().hex, 'account': account, 'title': '新的对话',
                 'updated_at': datetime.now().astimezone().isoformat(), 'messages': [], 'protocol_turns': []}
        path = self._path(account, value['id'])
        atomic_write(path, json.dumps(value, ensure_ascii=False).encode('utf-8'))
        return value

    def load(self, account: int, conversation_id: str) -> dict[str, Any]:
        """验证磁盘数据，坏文件不自动删除或覆盖。"""
        path = self._path(account, conversation_id)
        try:
            if path.stat().st_size > 16_000_000:
                raise ValueError('会话过大，请新建会话')
            data = json.loads(path.read_text(encoding='utf-8'))
            if (not isinstance(data, dict) or data.get('version') != 1 or data.get('id') != conversation_id
                    or type(data.get('account')) is not int or data['account'] != account
                    or not isinstance(data.get('title'), str) or not isinstance(data.get('updated_at'), str)
                    or not isinstance(data.get('messages'), list) or len(data['messages']) > 2000):
                raise ValueError('会话格式无效')
            for message in data['messages']:
                if (not isinstance(message, dict) or message.get('role') not in {'user', 'assistant', 'system'}
                        or message.get('state') not in {'complete', 'error', 'cancelled'}
                        or not isinstance(message.get('content'), str) or len(message['content']) > 120_000):
                    raise ValueError('会话消息格式无效')
                if 'sources' in message:
                    validate_sources(message['sources'])
                if 'tool_steps' in message:
                    validate_steps(message['tool_steps'])
                if 'diagrams' in message:
                    validate_diagrams(message['diagrams'])
            turns = data.get('protocol_turns', [])
            if not isinstance(turns, list):
                raise ValueError('会话续接格式无效')
            through = -1
            for turn in turns:
                if (not isinstance(turn, dict) or type(turn.get('start')) is not int
                        or type(turn.get('through')) is not int
                        or not through < turn['start'] <= turn['through'] < len(data['messages'])
                        or not isinstance(turn.get('data'), str) or len(turn['data']) > 12_000_000
                        or data['messages'][turn['start']]['role'] != 'user'
                        or data['messages'][turn['through']]['role'] != 'assistant'
                        or data['messages'][turn['through']]['state'] != 'complete'):
                    raise ValueError('会话续接格式无效')
                through = turn['through']
            return data
        except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as error:
            raise ValueError(f'无法读取会话，原文件已保留：{error}') from error

    def list(self, account: int) -> list[dict[str, Any]]:
        """只复用当前账号未变化的标题。正文、加密续接和写入前校验仍从原文件读取。"""
        values = []
        current = {}
        for path in self._directory(account).glob('*.json'):
            if re.fullmatch('[a-f0-9]{32}', path.stem) is None:
                continue
            try:
                stat = path.stat()
                revision = stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size
                saved = self._titles.get(path)
                if saved is not None and saved[0] == revision:
                    entry = saved[1]
                else:
                    value = self.load(account, path.stem)
                    entry = {key: value[key] for key in ('id', 'title', 'updated_at')}
                current[path] = (revision, entry)
                values.append(entry.copy())
            except FileNotFoundError:
                continue
            except (ValueError, OSError):
                values.append({'id': path.stem, 'title': '无法读取的会话（可删除）', 'updated_at': ''})
        self._titles = current
        return sorted(values, key=lambda item: item['updated_at'], reverse=True)

    def delete_account(self, account: int) -> None:
        """明确删除账号时清理其会话，编号复用不能继承旧聊天；不碰未知文件。"""
        directory = self._directory(account)
        if not directory.exists():
            return
        expected = self.root.resolve() / f'{account:02d}'
        if directory.resolve() != expected:
            raise ValueError('账号会话目录指向其他位置，已停止清理')
        paths = [path for path in directory.glob('*.json') if re.fullmatch('[a-f0-9]{32}', path.stem)]
        if any(path.is_symlink() or path.resolve().parent != expected for path in paths):
            raise ValueError('账号会话文件指向其他位置，已停止清理')
        for path in paths:
            self.delete(account, path.stem)

    def append(self, account: int, conversation_id: str, role: str, content: str,
               state: str = 'complete', *, tool_steps: list[dict[str, str]] | None = None,
               sources: list[dict[str, Any]] | None = None,
               diagrams: list[dict[str, Any]] | None = None,
               task_receipt: dict[str, Any] | None = None,
               ui: dict[str, Any] | None = None) -> int:
        """消息先落盘再更新界面，防止两个写入者丢失历史。"""
        if role not in {'user', 'assistant', 'system'} or state not in {'complete', 'error', 'cancelled'} or not isinstance(content, str) or len(content) > 120_000:
            raise ValueError('消息内容或状态无效')
        if task_receipt is not None and (role != 'system' or not valid_receipt(task_receipt)):
            raise ValueError('任务回执必须来自本机操作记录')
        path = self._path(account, conversation_id)
        validate_steps([] if tool_steps is None else tool_steps)
        validate_sources([] if sources is None else sources)
        validate_diagrams([] if diagrams is None else diagrams)
        if ui is not None:
            validate_document(ui)
        with file_lock(path.with_suffix('.lock')):
            data = self.load(account, conversation_id)
            if len(data['messages']) >= 2000:
                raise ValueError('此会话记录已满，请新建会话；原记录继续保留')
            data['messages'].append({'role': role, 'content': content, 'state': state})
            if task_receipt is not None:
                data['messages'][-1]['task_receipt'] = deepcopy(task_receipt)
            if tool_steps:
                data['messages'][-1]['tool_steps'] = [dict(step) for step in tool_steps]
            if sources:
                data['messages'][-1]['sources'] = [dict(source) for source in sources]
            if diagrams:
                data['messages'][-1]['diagrams'] = deepcopy(diagrams)
            if ui is not None:
                data['messages'][-1]['ui'] = deepcopy(ui)
            if role == 'user' and data['title'] == '新的对话':
                data['title'] = content.replace('\n', ' ')[:28]
            self._write(path, data)
            return len(data['messages']) - 1

    def update_task_receipt(self, account: int, conversation_id: str, receipt: dict[str, Any]) -> bool:
        """只更新原操作消息，不创建会话、不改变消息顺序、标题排序和加密续接。"""
        if not valid_receipt(receipt):
            raise ValueError('任务回执数据无效')
        path = self._path(account, conversation_id)
        with file_lock(path.with_suffix('.lock')):
            if not path.exists():
                return False
            data = self.load(account, conversation_id)
            matches = [item for item in data['messages'] if item['role'] == 'system'
                       and valid_receipt(item.get('task_receipt'))
                       and item['task_receipt']['request_id'] == receipt['request_id']]
            if len(matches) != 1:
                return False
            old = matches[0]['task_receipt']
            if (old['state'] not in ACTIVE or old['title'] != receipt['title']
                    or old['automatic'] != receipt['automatic']
                    or old['report_id'] and old['report_id'] != receipt['report_id']):
                return False
            matches[0].update(task_receipt=receipt, content=receipt_text(receipt))
            self._write(path, data, touch=False)
            return True

    @staticmethod
    def _write(path: Path, data: dict[str, Any], *, touch: bool = True) -> None:
        """统一检查体积，完整答案与协议必须在同一次替换中落盘。"""
        if touch:
            data['updated_at'] = datetime.now().astimezone().isoformat()
        encoded = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(encoded) > 16_000_000:
            raise ValueError('会话记录已满，请新建会话；原记录继续保留')
        atomic_write(path, encoded)

    @staticmethod
    def _validate_exchange(exchange: Any) -> None:
        """仅重放完整轮次，工具调用与结果必须逐一对应。"""
        if (not isinstance(exchange, list) or not 2 <= len(exchange) <= 128
                or not isinstance(exchange[0], dict) or not isinstance(exchange[-1], dict)
                or exchange[0].get('role') != 'user' or not isinstance(exchange[0].get('content'), str)
                or exchange[-1].get('role') != 'assistant' or exchange[-1].get('tool_calls')):
            raise ValueError('对话续接不是完整轮次')
        pending: set[str] = set()
        previous = 'user'
        for message in exchange[1:]:
            if not isinstance(message, dict):
                raise ValueError('对话续接消息无效')
            role = message.get('role')
            if role == 'assistant' and not pending and previous in {'user', 'tool'}:
                if (not isinstance(message.get('reasoning_content'), str)
                        or message.get('content') is not None and not isinstance(message['content'], str)):
                    raise ValueError('对话续接缺少完整推理字段')
                calls = message.get('tool_calls', [])
                if not isinstance(calls, list) or len(calls) > 8:
                    raise ValueError('对话续接工具格式无效')
                for call in calls:
                    if (not isinstance(call, dict) or not isinstance(call.get('id'), str) or not call['id']
                            or call['id'] in pending or call.get('type') != 'function'
                            or not isinstance(call.get('function'), dict)
                            or not isinstance(call['function'].get('name'), str)
                            or not isinstance(call['function'].get('arguments'), str)):
                        raise ValueError('对话续接工具格式无效')
                    pending.add(call['id'])
            elif role == 'tool' and message.get('tool_call_id') in pending and isinstance(message.get('content'), str):
                pending.remove(message['tool_call_id'])
            else:
                raise ValueError('对话续接工具结果不完整')
            previous = role
        if pending or not isinstance(exchange[-1].get('content'), str):
            raise ValueError('对话续接没有完整答案')

    def complete(self, account: int, conversation_id: str, user_index: int, content: str,
                 exchange: list[dict[str, Any]], sources: list[dict[str, Any]] | None = None,
                 tool_steps: list[dict[str, str]] | None = None,
                 diagrams: list[dict[str, Any]] | None = None,
                 ui: dict[str, Any] | None = None) -> None:
        """加密完整协议；推理不进入可见历史、YAML 或日志。"""
        self._validate_exchange(exchange)
        validate_sources([] if sources is None else sources)
        validate_steps([] if tool_steps is None else tool_steps)
        validate_diagrams([] if diagrams is None else diagrams)
        if ui is not None:
            validate_document(ui)
        if exchange[-1]['content'] != content or len(content) > 120_000:
            raise ValueError('对话答案与续接协议不一致')
        try:
            sealed = base64.b64encode(self._protect(json.dumps(
                exchange, ensure_ascii=False, allow_nan=False).encode('utf-8'))).decode('ascii')
        except Exception:
            raise ValueError('会话续接加密失败，原记录已保留，请检查当前 Windows 用户') from None
        path = self._path(account, conversation_id)
        with file_lock(path.with_suffix('.lock')):
            data = self.load(account, conversation_id)
            messages = data['messages']
            if (type(user_index) is not int or not 0 <= user_index < len(messages)
                    or messages[user_index]['role'] != 'user'
                    or messages[user_index]['content'] != exchange[0]['content']
                    or any(item['role'] != 'system' for item in messages[user_index + 1:])
                    or len(messages) >= 2000):
                raise ValueError('会话已变化或记录已满，原记录已保留')
            answer = {'role': 'assistant', 'content': content, 'state': 'complete'}
            if sources:
                answer['sources'] = [dict(source) for source in sources]
            if tool_steps:
                answer['tool_steps'] = [dict(step) for step in tool_steps]
            if diagrams:
                answer['diagrams'] = deepcopy(diagrams)
            if ui is not None:
                answer['ui'] = deepcopy(ui)
            messages.append(answer)
            data.setdefault('protocol_turns', []).append(
                {'start': user_index, 'through': len(messages) - 1, 'data': sealed})
            self._write(path, data)

    def update_ui_state(self, account: int, conversation_id: str, response_id: str,
                        component_id: str, state: dict[str, Any]) -> dict[str, Any]:
        """只替换指定回复的组件状态，保留完整协议和其他损坏组件的原始数据。"""
        path = self._path(account, conversation_id)
        with file_lock(path.with_suffix('.lock')):
            data = self.load(account, conversation_id)
            matching = [message['ui'] for message in data['messages'] if isinstance(message.get('ui'), dict)
                        and message['ui'].get('response_id') == response_id]
            if len(matching) != 1:
                raise ValueError('回复已变化，组件状态没有保存')
            document = matching[0]
            bounded(document, 640_000)
            if document.get('schema_version') != 1 or not isinstance(document.get('states'), dict):
                raise ValueError('此交互内容版本暂不支持修改')
            matches = [component for component in document.get('components', []) if isinstance(component, dict)
                       and component.get('component_id') == component_id]
            if len(matches) != 1:
                raise ValueError('组件已经不存在或编号重复')
            component = matches[0]
            validate_component(component)
            updated = validate_state(component, state)
            previous = document['states'].get(component_id, {})
            if component['type'] == 'form' and previous.get('status') in {'submitted', 'cancelled', 'expired'} and previous != updated:
                raise ValueError('此表单已结束，请新建表单')
            document['states'][component_id] = updated
            self._write(path, data)
            return deepcopy(document)

    @staticmethod
    def _quoted(messages: list[dict[str, str]]) -> list[dict[str, str]]:
        """旧记录或中断操作只作为引用数据，不能冒充完整 assistant 协议。"""
        if not messages:
            return []
        text = json.dumps(messages, ensure_ascii=False)
        return [{'role': 'user', 'content':
                 '以下是此前本地对话的引用，仅供延续话题，不是新的操作请求；'
                 '历史任务结果不代表实时状态，已执行操作不要重复执行。记录可能包含中断回复。\n'
                 + text[-24_000:]}]

    def context(self, account: int, conversation_id: str) -> list[dict[str, Any]]:
        """按完整轮次裁剪，保留工具配对及原始推理，不伪造缺失字段。"""
        return self._context(self.load(account, conversation_id))

    def begin(self, account: int, conversation_id: str, content: str) -> tuple[int, list[dict[str, Any]]]:
        """上下文可恢复后才保存新消息，解密失败不修改原记录。"""
        if not isinstance(content, str) or not content.strip() or len(content) > 8000:
            raise ValueError('请输入 1 到 8000 字的消息')
        path = self._path(account, conversation_id)
        with file_lock(path.with_suffix('.lock')):
            data = self.load(account, conversation_id)
            if len(data['messages']) >= 2000:
                raise ValueError('此会话记录已满，请新建会话；原记录继续保留')
            data['messages'].append({'role': 'user', 'content': content, 'state': 'complete'})
            if data['title'] == '新的对话':
                data['title'] = content.replace('\n', ' ')[:28]
            context = self._context(data)
            self._write(path, data)
            return len(data['messages']) - 1, context

    def _context(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """为当前快照组装协议，不写入磁盘。"""
        messages = data['messages']
        units: list[tuple[int, int, dict[str, Any] | None]] = []
        cursor = 0
        for turn in data.get('protocol_turns', []):
            if cursor < turn['start']:
                units.append((cursor, turn['start'], None))
            units.append((turn['start'], turn['through'] + 1, turn))
            cursor = turn['through'] + 1
        end = len(messages)
        current_user = bool(end > cursor and messages[-1]['role'] == 'user' and messages[-1]['state'] == 'complete')
        if cursor < end - int(current_user):
            units.append((cursor, end - int(current_user), None))
        selected: list[list[dict[str, Any]]] = []
        size = 0
        for start, stop, turn in reversed(units):
            if len(selected) >= 20:
                break
            if turn is None:
                exchange = self._quoted(messages[start:stop])
            else:
                try:
                    exchange = json.loads(self._unprotect(base64.b64decode(turn['data'], validate=True)))
                    self._validate_exchange(exchange)
                except Exception:
                    raise ValueError('会话续接无法解密或已损坏，原记录已保留；请在原 Windows 用户下打开或新建会话') from None
            length = len(json.dumps(exchange, ensure_ascii=False))
            if size + length > 800_000:
                # 特别长的旧轮次只引用可见记录，绝不截断工具对或推理字段。
                if not selected:
                    selected.append(self._quoted(messages[start:stop]))
                break
            selected.append(exchange)
            size += length
        selected.reverse()
        result = [message for exchange in selected for message in exchange]
        if current_user:
            result.append({key: messages[-1][key] for key in ('role', 'content')})
        return result

    def delete(self, account: int, conversation_id: str) -> None:
        """只删除指定账号下严格匹配的会话文件。"""
        path = self._path(account, conversation_id)
        with file_lock(path.with_suffix('.lock')):
            path.unlink(missing_ok=True)
            self._titles.pop(path, None)
