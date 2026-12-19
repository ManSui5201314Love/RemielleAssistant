"""面向当前账号的有限业务工具，调用者负责在界面线程执行。"""
from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import Future
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol
from uuid import uuid4

from one_dragon.base.config.schedule_config import ScheduleTask
from one_dragon.base.operation.application.application_const import (
    DEFAULT_GROUP_ID,
    ONE_DRAGON_APP_ID,
)
from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_state import (
    ApplicationRunResult,
    summarize_outcome,
)
from one_dragon.utils.log_utils import log
from zzz_od.ai.task_receipt import MAX_ROWS, PHASES, TASK_STATES, safe_reason

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_selection import (
        ApplicationSelection,
    )
    from zzz_od.context.zzz_context import ZContext


class ScheduleHost(Protocol):
    """复用当前窗口的定时宿主，不建立另一份队列。"""

    service: Any
    error_message: str

    def submit_plan(self, selection: ApplicationSelection, generation: int) -> Future[ApplicationRunResult]: ...

    def upsert(self, task: ScheduleTask) -> bool: ...

    def remove(self, task_id: str) -> bool: ...


def _definition(name: str, description: str, properties: dict[str, Any],
                required: list[str]) -> dict[str, Any]:
    return {'type': 'function', 'function': {
        'name': name, 'description': description,
        'parameters': {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False},
    }}


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _definition('get_account_state', '询问今天当前账号该做什么时优先选 daily，一次读取已启用日常的配置缺项、定时计划、最近执行记录与米游社便笺。运行概况选 summary/runtime，本地估算电量选 energy；不传 section 保留本地完整快照。详细查询使用分页工具。', {
        'section': {'type': 'string', 'enum': ['all', 'summary', 'runtime', 'energy', 'daily']}}, []),
    _definition('get_task_options', '查询当前账号可加入清单的任务、日常偏好与副本。query 可用材料名如丁尼，返回真实 mission_id 所对应的 id。',
                {'query': {'type': 'string'}}, []),
    _definition('draft_task_plan', '生成可编辑的一次性清单，必须等用户按开始。日常默认不传参数，明确指定的任务按顺序传 app_ids。刷本须包含 charge_plan，使用查询得到的 mission_id，次数和用完电量二选一。', {
        'app_ids': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1, 'maxItems': 60, 'uniqueItems': True},
        'mission_id': {'type': 'string'}, 'times': {'type': 'integer', 'minimum': 1, 'maximum': 99},
        'until_empty': {'type': 'boolean'},
    }, []),
    _definition('get_task_followup', '核对任务进度、未完成原因和当前处理办法。默认查本会话最近回执，可指定本会话 request_id。仅当用户明确问本机上次运行时用 latest_run。', {
        'request_id': {'type': 'string'}, 'source': {'type': 'string', 'enum': ['conversation', 'latest_run']}}, []),
    _definition('open_task_settings', '按用户要求打开某一项当前缺少的配置，不修改配置。只传本轮 get_task_followup 返回的 target_id。',
                {'target_id': {'type': 'string'}}, ['target_id']),
    _definition('retry_task_item', '用户明确要求补跑单项时使用。只传本轮 get_task_followup 返回的 target_id。按现有授权设置执行。',
                {'target_id': {'type': 'string'}}, ['target_id']),
    _definition('get_run_result', '查询此前 start_task 返回的 request_id 的真实结果；accepted 不等于 completed。', {'request_id': {'type': 'string'}}, ['request_id']),
    _definition('start_task', '启动单项任务。安排日常、刷本或多项任务请使用 draft_task_plan。', {'app_id': {'type': 'string'}}, ['app_id']),
    _definition('control_task', '暂停、继续或停止指定 run_id 的当前账号任务。先读取最新运行身份。按用户的工具授权设置执行，不能控制过期或其他账号的运行。', {
        'run_id': {'type': 'string'}, 'action': {'type': 'string', 'enum': ['pause', 'resume', 'stop']}}, ['run_id', 'action']),
    _definition('save_schedule', '创建或编辑当前账号的计划（编辑需带已有 id）。时间是电脑本地时间，应用需保持运行。按用户的工具授权设置执行。', {
        'id': {'type': 'string'}, 'name': {'type': 'string'}, 'app_id': {'type': 'string'},
        'time': {'type': 'string', 'description': 'HH:mm，24 小时制'},
        'repeat': {'type': 'string', 'enum': ['daily', 'weekly', 'once']},
        'weekdays': {'type': 'array', 'items': {'type': 'integer', 'minimum': 1, 'maximum': 7}},
        'date': {'type': 'string', 'description': 'YYYY-MM-DD，一次性计划必填'},
        'enabled': {'type': 'boolean'},
    }, ['name', 'app_id', 'time']),
    _definition('delete_schedule', '删除当前账号的指定计划，按用户的工具授权设置执行。不会停止已经运行的任务。', {'id': {'type': 'string'}}, ['id']),
]

_PAGING: dict[str, Any] = {'offset': {'type': 'integer', 'minimum': 0, 'maximum': 2000},
                           'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20}}
TOOL_DEFINITIONS.extend([
    _definition('list_tasks', '查询当前账号可运行任务及其真实 app_id、本地完成记录。可按名称或 id 搜索；用 app_id 精确查询。返回 next_offset 时可继续翻页。', {
        'query': {'type': 'string'}, 'app_id': {'type': 'string'}, **_PAGING}, []),
    _definition('list_schedules', '分页查看当前账号定时计划、启用状态、忙碌策略与下次时间。可按名称搜索或用 id 精确查计划；其他账号的计划不可见。', {
        'query': {'type': 'string'}, 'id': {'type': 'string'}, **_PAGING}, []),
    _definition('get_execution_history', '分页查询当前账号的运行报告。state 是运行结束原因，outcome 和 counts 表示逐项完成情况。用 report_id 指定一份报告，分页读取其中的任务名称、状态与原因。', {
        'app_id': {'type': 'string'},
        'report_id': {'type': 'string'},
        'state': {'type': 'string', 'enum': ['running', 'completed', 'failed', 'stopped', 'not_started', 'interrupted']},
        **_PAGING}, []),
])
READ_TOOL_NAMES: frozenset[str] = frozenset({'get_account_state', 'get_task_options', 'get_task_followup', 'get_run_result', 'list_tasks', 'list_schedules', 'get_execution_history'})


@dataclass(frozen=True, slots=True)
class StartCheck:
    """只保留用户确认的任务顺序和允许跳过的缺项。"""

    enabled: tuple[str, ...]
    skipped: tuple[ApplicationIssue, ...] = ()


@dataclass(slots=True)
class ToolRequest:
    """具体、已校验但尚未执行的操作，持有确认前的目标副本。"""

    name: str
    arguments: dict[str, Any]
    account: int
    title: str
    details: str
    guard: Any = None
    task: ScheduleTask | None = None
    start_check: StartCheck | None = None


class GameTools:
    """不包含网络、Qt、任意命令或文件读取接口。"""

    def __init__(self, ctx: ZContext, schedules: ScheduleHost) -> None:
        self.ctx: ZContext = ctx
        self.schedules: ScheduleHost = schedules
        self._runs: dict[str, tuple[int, Future[ApplicationRunResult]]] = {}

    def account_name(self, account: int) -> str:
        """确认期间若切换或删除账号，拒绝旧请求。"""
        if self.ctx.current_instance_idx != account:
            raise ValueError('当前账号已经改变，请在新账号中重新提出操作')
        instance = next((item for item in self.ctx.one_dragon_config.instance_list if item.idx == account), None)
        if instance is None:
            raise ValueError('目标账号已不存在')
        return instance.name

    def _app(self, app_id: str) -> str:
        run = self.ctx.run_context
        if not self.ctx.ready_for_application:
            raise ValueError('应用尚未初始化完成，请稍后重试')
        if not run.is_app_registered(app_id) or (app_id != ONE_DRAGON_APP_ID and not run.is_app_standalone_available(app_id)):
            raise ValueError('任务不存在或不能单独运行，请重新读取可用任务')
        return self.task_name(app_id)

    @staticmethod
    def validate(name: str, arguments: dict[str, Any]) -> None:
        """模型 schema 只是提示，实际执行前仍严格校验每个字段。"""
        definition = next((item['function'] for item in TOOL_DEFINITIONS if item['function']['name'] == name), None)
        if definition is None or not isinstance(arguments, dict):
            raise ValueError('此工具不在应用允许的列表中')
        schema = definition['parameters']
        if set(arguments) - set(schema['properties']) or set(schema['required']) - set(arguments):
            raise ValueError('工具参数包含未知字段或缺少必要字段')
        for key, value in arguments.items():
            field = schema['properties'][key]
            kind = field['type']
            if kind == 'string' and (not isinstance(value, str) or not value.strip() or len(value) > 200):
                raise ValueError(f'{key} 必须是长度不超过 200 的非空文本')
            if kind == 'boolean' and type(value) is not bool:
                raise ValueError(f'{key} 必须是开关值')
            if kind == 'integer' and (type(value) is not int or not field['minimum'] <= value <= field['maximum']):
                raise ValueError(f'{key} 必须是 {field["minimum"]} 至 {field["maximum"]} 的整数')
            if kind == 'array' and key == 'app_ids':
                if (not isinstance(value, list) or not field['minItems'] <= len(value) <= field['maxItems']
                        or any(not isinstance(item, str) or not 1 <= len(item) <= 100 for item in value)
                        or len(set(value)) != len(value)):
                    raise ValueError('清单须包含 1 至 60 个不重复的任务编号')
            elif kind == 'array' and (not isinstance(value, list) or len(value) > 7 or any(type(day) is not int or day < 1 or day > 7 for day in value)):
                raise ValueError('星期必须是 1 到 7 的整数列表')
            if 'enum' in field and value not in field['enum']:
                raise ValueError(f'{key} 不是允许的选项')

    def read(self, name: str, arguments: dict[str, Any], account: int) -> dict[str, Any]:
        """只返回明确允许的字段，绝不序列化整份账号配置。"""
        self.validate(name, arguments)
        self.account_name(account)
        if name == 'get_account_state':
            return self.snapshot(account, arguments.get('section', 'all'))
        if name in {'list_tasks', 'list_schedules', 'get_execution_history'}:
            return self._query(name, arguments, account)
        if name != 'get_run_result':
            raise ValueError('写操作必须先经过确认')
        return self.run_result(arguments['request_id'], account)

    def forget_account(self, account: int) -> None:
        """删除账号后即使编号复用，也不能查询原来的运行请求。"""
        self._runs = {key: entry for key, entry in self._runs.items() if entry[0] != account}

    def run_future(self, request_id: str, account: int) -> Future[ApplicationRunResult] | None:
        entry = self._runs.get(request_id)
        return entry[1] if entry and entry[0] == account else None

    def task_name(self, app_id: str) -> str:
        if app_id == ONE_DRAGON_APP_ID:
            return '每日任务'
        run = self.ctx.run_context
        if not self.ctx.ready_for_application or not run.is_app_registered(app_id):
            return '未知任务'
        return (run.get_application_name(app_id) or '未知任务')[:100]

    def task_row(self, row: dict[str, Any]) -> dict[str, str]:
        app_id = row['app_id']
        return {'app_id': app_id, 'name': self.task_name(app_id), 'state': row['state'],
                'status': safe_reason(row.get('status'))}

    def pending_run(self, account: int) -> bool:
        """运行上下文更新前，已受理的请求也应避免重复提交。"""
        return any(owner == account and not future.done() for owner, future in self._runs.values())

    def track_run(self, account: int, future: Future[ApplicationRunResult] | None) -> dict[str, Any]:
        """普通启动和报告单项重试共用请求编号、查询、清理和恢复机制。"""
        if future is None:
            return {'ok': False, 'state': 'not_started', 'error': '运行状态已经变化或忙碌，本次没有启动'}
        request_id = uuid4().hex
        self._runs[request_id] = (account, future)
        # 只清理已结束的最旧请求，不丢弃仍在执行的身份。
        for key, (_, pending) in tuple(self._runs.items()):
            if len(self._runs) <= 30:
                break
            if pending.done():
                del self._runs[key]
        return {'ok': True, 'state': 'accepted', 'request_id': request_id,
                'message': '已受理，尚未完成；请通过 get_run_result 查询真实结果'}

    def run_result(self, request_id: str, account: int) -> dict[str, Any]:
        """模型查询和已受理的本地回执共用同一个 Future，不观察其他运行。"""
        entry = self._runs.get(request_id)
        if entry is None or entry[0] != account:
            return {'ok': False, 'error': '当前账号没有这个任务请求；可读取当前状态和执行历史'}
        future = entry[1]
        if not future.done():
            live = getattr(self.ctx.run_context, 'submission_progress', None)
            progress = live(future) if callable(live) else None
            value: dict[str, Any] = {'ok': True, 'state': 'running', 'message': '任务尚无最终结果'}
            if progress and progress.get('instance_idx') == account and progress.get('phase') in PHASES:
                rows = [row for row in progress['tasks'] if row['instance_idx'] == account and row['state'] in TASK_STATES]
                value.update(phase=progress['phase'], report_id=progress.get('report_id'),
                             run_id=progress.get('run_id'), tasks=[self.task_row(row) for row in rows[:MAX_ROWS]],
                             total=len(rows))
            return value
        if future.cancelled():
            return {'ok': True, 'state': 'cancelled'}
        try:
            result = future.result()
        except Exception:
            log.error('对话提交的任务线程异常，请检查运行日志')
            return {'ok': False, 'state': 'failed', 'error': '执行线程发生异常，请查看运行日志'}
        if not isinstance(result, ApplicationRunResult) or result.instance_idx != account:
            return {'ok': False, 'state': 'unknown', 'error': '无法核对原任务的账号和结果，请查看运行报告'}
        rows = [row for row in result.task_results if row.instance_idx == account]
        status = result.status or (result.operation_result.status if result.operation_result is not None else '')
        status = safe_reason(status) if len(rows) == len(result.task_results) else ''
        # 同一份报告可能包含多个账号，其他账号的失败不能改变本账号的任务结论。
        outcome = result.outcome if len(rows) == len(result.task_results) else replace(result, task_results=tuple(rows)).outcome
        return {'ok': True, 'state': outcome, 'success': outcome == 'completed',
                'run_id': result.run_id, 'report_id': result.report_id, 'status': status,
                'tasks': [self.task_row(asdict(row)) for row in rows[:MAX_ROWS]],
                'total': len(rows), 'truncated': len(rows) > MAX_ROWS}

    def restore_result(self, request_id: str, account: int, report_id: str) -> dict[str, Any]:
        """仅供原账号的历史消息恢复，绝不根据相似名称或时间猜测是哪一次任务。"""
        future = self.run_future(request_id, account)
        if future is not None and future.done():
            return self.run_result(request_id, account)
        if report_id:
            history = getattr(self.ctx, 'execution_history', None)
            if history is not None:
                for report in history.cached_snapshot():
                    if report['id'] != report_id or report['instance_idx'] != account or report['state'] == 'running':
                        continue
                    owned = [row for row in report['tasks'] if row['instance_idx'] == account]
                    return {'state': summarize_outcome(report['state'], (row['state'] for row in owned)),
                            'tasks': [self.task_row(row) for row in owned[:MAX_ROWS]], 'total': len(owned),
                            'status': safe_reason(report['status']) if len(owned) == len(report['tasks']) else '',
                            'report_id': report_id}
        return {'state': 'unknown', 'status': '没有收到最终结果，请在运行报告中核对', 'report_id': report_id}

    def _applications(self, account: int) -> list[dict[str, Any]]:
        """只暴露可独立运行的任务及有限记录，不读取整份配置。"""
        if not self.ctx.ready_for_application:
            raise ValueError('应用尚未初始化完成，请稍后查询任务')
        run = self.ctx.run_context
        group = self.ctx.app_group_manager.get_one_dragon_group_config(account)
        enabled = {item.app_id: item.enabled for item in group.app_list}
        values = []
        for app_id in dict.fromkeys([ONE_DRAGON_APP_ID, *run.standalone_apps]):
            record = run.get_run_record(app_id, account)
            values.append({'id': app_id, 'name': self.task_name(app_id),
                           'enabled_in_daily': enabled.get(app_id, False),
                           'record_status': record.run_status_under_now if record else None,
                           'last_run_at': record.run_time_float if record else None})
        return values

    def _schedules(self, account: int) -> list[dict[str, Any]]:
        """计划以当前账号为边界，编辑前可精确读取策略与时间。"""
        return [{**{key: deepcopy(getattr(task, key)) for key in ('id', 'name', 'app_id', 'enabled', 'repeat', 'time',
                                                                 'weekdays', 'date', 'last_status', 'busy_policy')},
                 'next_run': self._next_run(task)}
                for task in self.schedules.service.tasks if task.instance_idx == account]

    def _history(self, arguments: dict[str, Any], account: int,
                 value: dict[str, Any]) -> list[dict[str, Any]]:
        """报告列表给出实际计数，指定报告时按页返回该账号的子任务。"""
        requested = arguments.get('report_id')
        if requested and ('state' in arguments or 'app_id' in arguments):
            raise ValueError('按报告编号查询明细时请只传 report_id 和分页参数')
        history = self.ctx.execution_history
        reports = history.snapshot()
        if history.error:
            value['warning'] = '报告暂时无法刷新，返回的是最后已知记录'
        items = []
        for report in reports:
            if report.get('instance_idx') != account or (requested and report['id'] != requested):
                continue
            if any(report.get(key) != arguments[key] for key in ('app_id', 'state') if key in arguments):
                continue
            tasks = report.get('tasks', [])
            owned = [row for row in tasks if row.get('instance_idx') == account]
            counts = Counter(row['state'] for row in owned)
            item = {key: report.get(key) for key in ('id', 'app_id', 'state', 'started_at', 'finished_at')}
            item.update(name=self.task_name(report['app_id']), counts=dict(counts),
                        outcome=summarize_outcome(report['state'], counts),
                        status=safe_reason(report.get('status')) if len(owned) == len(tasks) else '')
            if requested:
                value.update(report=item, kind='tasks')
                return owned
            items.append(item)
        if requested:
            value.update(ok=False, error='当前账号找不到这份报告，可能已超出保留范围')
        return items

    def _query(self, name: str, arguments: dict[str, Any], account: int) -> dict[str, Any]:
        """先按账号及条件筛选，再分页；空列表是有效结果，读取失败由调用层明确报告。"""
        value: dict[str, Any] = {'ok': True, 'account': {'index': account, 'name': self.account_name(account)},
                                 'observed_at': datetime.now().astimezone().isoformat(), 'source': '本地记录，非实时游戏接口'}
        if name == 'list_tasks':
            items = self._applications(account)
            value['record_status_meaning'] = {'0': '待运行', '1': '已完成', '2': '失败', '3': '运行中'}
            if 'app_id' in arguments:
                items = [item for item in items if item['id'] == arguments['app_id']]
        elif name == 'list_schedules':
            items = self._schedules(account)
            value['note'] = '电脑本地时间；电脑和应用需要保持运行'
            if 'id' in arguments:
                items = [item for item in items if item['id'] == arguments['id']]
        else:
            items = self._history(arguments, account, value)
        if 'query' in arguments:
            query = arguments['query'].casefold()
            items = [item for item in items if query in f'{item["id"]} {item["name"]}'.casefold()]
        start, limit = arguments.get('offset', 0), arguments.get('limit', 10)
        page = items[start:start + limit]
        if value.get('kind') == 'tasks':
            page = [self.task_row(row) for row in page]
        value.update(items=page, total=len(items),
                     next_offset=start + limit if start + limit < len(items) else None)
        return value

    def snapshot(self, account: int, section: str = 'all') -> dict[str, Any]:
        """任务、电量与计划独立读取，部分不可用时不编造默认成功状态。"""
        if section == 'daily':
            return self._daily_context(account)
        name = self.account_name(account)
        value: dict[str, Any] = {'ok': True, 'account': {'index': account, 'name': name},
                                 'observed_at': datetime.now().astimezone().isoformat(),
                                 'runtime': self.ctx.run_context.execution_snapshot(),
                                 'ready': self.ctx.ready_for_application}
        if not self.ctx.ready_for_application or section in {'summary', 'runtime'}:
            return value
        run = self.ctx.run_context
        if section == 'all':
            try:
                value['applications'] = self._applications(account)
                value['record_status_meaning'] = {'0': '待运行', '1': '已完成', '2': '失败', '3': '运行中'}
            except Exception:
                value['applications_error'] = '任务记录暂不可用，请在任务页面检查配置'
        try:
            charge = run.get_run_record('charge_plan', account)
            estimated = charge.get_estimated_charge_power() if charge is not None else -1
            value['energy'] = {'estimated': estimated if estimated >= 0 else None, 'maximum': 240,
                               'source': '上次识别记录加自然恢复估算，非实时数据',
                               'recorded_at': charge.charge_power_snapshot[1] if charge is not None else None}
        except Exception:
            value['energy'] = {'estimated': None, 'source': '电量记录暂不可用'}
        if section == 'energy':
            return value
        try:
            value['schedules'] = self._schedules(account)
            value['schedule_note'] = '电脑本地时间；电脑和应用需要保持运行'
        except Exception:
            value['schedules_error'] = '定时计划暂不可用，请在定时计划页面检查'
        history = self._query('get_execution_history', {'limit': 10}, account)
        value['recent_runs'] = history['items']
        if history.get('warning'):
            value['history_note'] = history['warning']
        return value

    def _daily_context(self, account: int) -> dict[str, Any]:
        """汇总日常所需的本地事实，读取失败只影响对应部分。"""
        result = self.snapshot(account, 'energy')
        sections: dict[str, Any] = {}
        readers = {
            'tasks': lambda: self._daily_tasks(account),
            'schedules': lambda: self._schedules(account),
            'history': lambda: self._query('get_execution_history', {'limit': 10}, account),
        }
        for name, read in readers.items():
            if not self.ctx.ready_for_application and name == 'tasks':
                sections[name] = {'ok': False, 'error': '任务尚未初始化完成，请稍后查询'}
                continue
            try:
                data = read()
                if name == 'history':
                    sections[name] = {'ok': True, 'data': data['items'], 'source': data['source']}
                    if data.get('warning'):
                        sections[name]['warning'] = data['warning']
                else:
                    sections[name] = {'ok': True, 'data': data[:20], 'total': len(data), 'truncated': len(data) > 20}
            except (OSError, ValueError, RuntimeError, AttributeError, KeyError, TypeError):
                log.exception('日常账号摘要读取本地 %s 失败', name)
                sections[name] = {'ok': False, 'error': '这部分本地记录暂不可用，请查看运行日志'}
        result.update(sections=sections, partial=any(not part['ok'] or part.get('warning') for part in sections.values()),
                      record_status_meaning={'0': '待运行', '1': '已完成', '2': '失败', '3': '运行中'},
                      source='当前账号的本地运行、配置与计划记录')
        return result

    def _daily_tasks(self, account: int) -> list[dict[str, Any]]:
        """检查已启用日常的既有前置条件，不创建或启动应用。"""
        tasks = [item for item in self._applications(account) if item['enabled_in_daily']]
        for item in tasks[:20]:
            issues = self.ctx.get_application_issues(item['id'], account, DEFAULT_GROUP_ID)
            item['preparation'] = {'ok': not issues, 'issues': [
                {**asdict(issue), 'message': self.issue_text(issue)} for issue in issues]}
        return tasks

    @staticmethod
    def with_daily_notes(local: dict[str, Any], notes: dict[str, Any]) -> dict[str, Any]:
        """便笺保持接口来源和原查询时间，不替换本地执行结论。"""
        result = deepcopy(local)
        fields = {'ok', 'state', 'error', 'source', 'observed_at', 'cached', 'energy', 'engagement',
                  'scratch_card', 'video_store', 'bounty_commission', 'survey_points', 'weekly_task'}
        snapshot = {key: deepcopy(value) for key, value in notes.items() if key in fields}
        if isinstance(notes.get('role'), dict):
            snapshot['role'] = {key: value for key, value in notes['role'].items()
                                if key in {'nickname', 'level', 'region_name'}}
        snapshot.setdefault('ok', False)
        result['sections']['miyoushe'] = snapshot
        result['partial'] = bool(result.get('partial') or not snapshot['ok'])
        result['note'] = '米游社便笺是接口快照，本地记录是自动任务结果；未知与过期数据需要分别说明。'
        return result

    def _next_run(self, task: ScheduleTask) -> str | None:
        moment = self.schedules.service.next_run(task, datetime.now())
        return moment.isoformat() if moment else None

    @staticmethod
    def issue_text(issue: ApplicationIssue) -> str:
        if issue.code == 'config_error':
            return '配置读取失败，请检查当前账号的任务设置'
        return safe_reason(issue.message)

    def _check_start(self, app_id: str, account: int) -> StartCheck:
        """复用执行入口的检查，不把无法读取的配置当成可跳过的缺项。"""
        run = self.ctx.run_context
        issues = run.get_application_issues(app_id, account, DEFAULT_GROUP_ID)
        if issues:
            raise ValueError(f'{self.task_name(app_id)}未启动。{self.issue_text(issues[0])}')
        if app_id != ONE_DRAGON_APP_ID:
            return StartCheck((app_id,))
        group = self.ctx.app_group_manager.get_one_dragon_group_config(account)
        enabled = tuple(task.app_id for task in group.app_list if task.enabled)
        if not enabled:
            raise ValueError('还没有启用每日任务，请先在任务页选择要运行的项目')
        skipped = tuple(run.get_group_issues(account, DEFAULT_GROUP_ID))
        blocked = next((issue for issue in skipped if not issue.can_skip_task), None)
        if blocked:
            raise ValueError(f'{self.task_name(blocked.app_id)}未通过检查。{self.issue_text(blocked)}')
        if not set(enabled).difference(issue.app_id for issue in skipped):
            raise ValueError(f'已启用的任务都缺少配置。{self.task_name(skipped[0].app_id)} · {self.issue_text(skipped[0])}')
        return StartCheck(enabled, skipped)

    def prepare(self, name: str, arguments: dict[str, Any], account: int) -> ToolRequest:
        """冻结确认卡的具体对象，确认后再校验一次当前状态。"""
        self.validate(name, arguments)
        account_name = self.account_name(account)
        request = ToolRequest(name, dict(arguments), account, '', f'账号：{account_name}\n')
        run = self.ctx.run_context
        if name == 'start_task':
            app_name = self._app(arguments['app_id'])
            if run.is_busy:
                raise ValueError('已有任务正在运行、准备或收尾，请等待结束；本次没有排队')
            request.guard = run.stop_generation
            request.start_check = self._check_start(arguments['app_id'], account)
            request.title = f'启动 {app_name}'
            skipped = request.start_check.skipped
            if skipped:
                request.details += '以下任务将跳过，其余照常运行。\n'
                request.details += '\n'.join(f'{self.task_name(issue.app_id)} · {self.issue_text(issue)}'
                                             for issue in skipped)
            elif arguments['app_id'] == ONE_DRAGON_APP_ID:
                request.details += '、'.join(self.task_name(app) for app in request.start_check.enabled)
            else:
                request.details += f'按当前配置运行{app_name}'
        elif name == 'control_task':
            snapshot = run.execution_snapshot()
            if snapshot['run_id'] != arguments['run_id'] or snapshot['instance_idx'] != account:
                raise ValueError('运行身份已改变或不属于当前账号，请重新读取状态')
            labels = {'pause': '暂停', 'resume': '继续', 'stop': '停止'}
            request.title = f"{labels[arguments['action']]}当前任务"
            request.details += f"操作：{request.title}\n运行编号：{arguments['run_id']}"
        elif name in {'save_schedule', 'delete_schedule'}:
            existing = next((task for task in self.schedules.service.tasks if task.id == arguments.get('id')), None)
            if 'id' in arguments and (existing is None or existing.instance_idx != account):
                raise ValueError('此计划已不存在或不属于当前账号')
            request.guard = asdict(existing) if existing is not None else None
            if name == 'delete_schedule':
                request.title = '删除定时计划'
                request.details += f'计划：{existing.name}\n删除后不再触发，不停止已经运行的任务。'
            else:
                self._app(arguments['app_id'])
                fields = dict(arguments)
                fields.pop('id', None)
                task = replace(existing, **fields) if existing else ScheduleTask(
                    id=uuid4().hex, instance_idx=account, **fields)
                if task.repeat == 'once' and datetime.fromisoformat(f'{task.date}T{task.time}') <= datetime.now():
                    raise ValueError('一次性计划的时间必须晚于现在')
                request.task = task
                request.title = '修改定时计划' if existing else '创建定时计划'
                repeat = {'daily': '每天', 'weekly': f'每周 {task.weekdays}', 'once': f'仅 {task.date}'}[task.repeat]
                request.details += (f'计划：{task.name}\n任务：{run.get_application_name(task.app_id)}\n'
                                    f'时间：{repeat} {task.time}（电脑本地时间）\n'
                                    f'状态：{"启用" if task.enabled else "停用"}\n'
                                    f'忙碌时{"排队" if task.busy_policy == "queue" else "跳过"}；电脑和应用需要保持运行。')
        else:
            raise ValueError('此工具不是可确认的操作')
        return request

    def execute(self, request: ToolRequest) -> dict[str, Any]:
        """仅由已确认的界面请求调用；不得在 Provider 工作线程里直接调用。"""
        self.account_name(request.account)
        run = self.ctx.run_context
        if request.name == 'start_task':
            self._app(request.arguments['app_id'])
            if request.start_check != self._check_start(request.arguments['app_id'], request.account):
                raise ValueError('确认期间任务选择或配置缺项已改变，本次没有启动，请重新核对')
            future = run.submit_application(request.arguments['app_id'], request.account, DEFAULT_GROUP_ID,
                                            single_instance=True, expected_stop_generation=request.guard)
            return self.track_run(request.account, future)
        if request.name == 'control_task':
            ok = run.control_execution(request.arguments['run_id'], request.account, request.arguments['action'])
            return {'ok': ok, 'state': 'requested' if ok else 'not_applied',
                    'message': '操作请求已提交，停止后仍需等待收尾' if ok else '运行身份或阶段已变化，本次没有操作'}
        if request.name not in {'save_schedule', 'delete_schedule'}:
            raise ValueError('此工具不能直接执行')
        current = next((task for task in self.schedules.service.tasks if task.id == request.arguments.get('id')), None)
        if (asdict(current) if current else None) != request.guard:
            raise ValueError('确认期间计划已改变，请重新读取计划后操作')
        if request.name == 'save_schedule' and request.task is not None:
            ok = self.schedules.upsert(request.task)
            return {'ok': ok, 'state': 'saved' if ok else 'failed', 'id': request.task.id,
                    'message': '计划已保存' if ok else '计划保存失败，请在定时计划页面查看错误'}
        if request.name == 'delete_schedule':
            ok = self.schedules.remove(request.arguments['id'])
            return {'ok': ok, 'state': 'deleted' if ok else 'failed',
                    'message': '计划已删除' if ok else '删除失败，请在定时计划页面查看错误'}
        raise ValueError('操作不在允许列表中')

    @staticmethod
    def describe_result(result: dict[str, Any]) -> str:
        """生成写入本地审计的有限结果，不包含 Provider 内部消息。"""
        return json.dumps(result, ensure_ascii=False)
