"""聊天中的任务追问和本机按钮共用原报告，绝不从显示名称推断执行目标。"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from one_dragon.base.operation.application.application_const import DEFAULT_GROUP_ID
from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.base.operation.application.application_run_state import (
    summarize_outcome,
)
from zzz_od.ai.game_tools import GameTools, ToolRequest
from zzz_od.ai.task_receipt import ACTIVE, MAX_ROWS, safe_reason, valid_receipt
from zzz_od.gui.services.execution_report_actions import (
    ReportTaskAction,
    inspect_report_task,
    retry_report_task,
)
from zzz_od.gui.services.execution_report_presenter import task_needs_attention

TASK_ACTIONS = frozenset({'open_task_settings', 'retry_task_item'})


@dataclass(frozen=True, slots=True)
class TaskTarget:
    """仅在本机当前轮次内保留，模型只拿到随机编号。"""

    account: int
    report_id: str
    index: int
    app_id: str
    group_id: str
    state: str
    status: str


TaskTargets = dict[str, tuple[TaskTarget, str]]


def conversation_receipt(messages: list[dict[str, Any]], request_id: str = '') -> dict[str, Any] | None:
    """只信任当前账号当前会话中的系统回执。"""
    for message in reversed(messages):
        receipt = message.get('task_receipt')
        if (message.get('role') == 'system' and valid_receipt(receipt)
                and (not request_id or request_id == receipt['request_id'])):
            return receipt
    return None


def _reason(check: ReportTaskAction) -> str:
    if check.issues:
        return GameTools.issue_text(check.issues[0])
    if check.message.startswith(('检查重试条件失败', '提交重试失败')):
        return '任务检查或提交失败，请在本机查看运行日志'
    return safe_reason(check.message)


def _owned(report: dict[str, Any], account: int) -> list[dict[str, Any]]:
    return [row for row in report['tasks'] if row['instance_idx'] == account]


class ChatTaskActions:
    """由主线程调用，查询不触发运行，确认时重新读盘和检查实时条件。"""

    def __init__(self, tools: GameTools) -> None:
        self.tools = tools
        self.ctx = tools.ctx
        self.open_settings: Callable[[ApplicationIssue], bool] | None = None

    def _reports(self, account: int) -> list[dict[str, Any]]:
        history = getattr(self.ctx, 'execution_history', None)
        if history is None:
            return []
        reports = history.snapshot()
        if history.error:
            return []
        return [report for report in reports if report['instance_idx'] == account]

    @staticmethod
    def _target(account: int, report_id: str, index: int, row: dict[str, Any]) -> TaskTarget:
        return TaskTarget(account, report_id, index, row['app_id'], row['group_id'], row['state'], row['status'])

    def _check(self, target: TaskTarget, reports: list[dict[str, Any]]) -> tuple[dict[str, Any], ReportTaskAction]:
        for report in reports:
            rows = _owned(report, target.account)
            if report['id'] != target.report_id:
                if any(row['state'] != 'disabled' and row['app_id'] == target.app_id and
                       row['group_id'] == target.group_id for row in rows):
                    raise ValueError('这项任务已有更新的运行记录，请先查看最新结果')
                continue
            if report['state'] == 'running' or not 0 <= target.index < len(rows):
                break
            row = rows[target.index]
            if (target != self._target(target.account, report['id'], target.index, row)
                    or not task_needs_attention(row['state'], row['status'])):
                break
            if target.app_id.startswith('group_'):
                raise ValueError('请分别处理单项任务，不能补跑整个任务组')
            if self.tools.pending_run(target.account):
                raise ValueError('已有任务在运行，请等它结束再操作')
            return row, inspect_report_task(self.ctx, row)
        raise ValueError('原运行报告已变化或无法读取，请重新核对')

    def _receipt_row(self, receipt: dict[str, Any], report: dict[str, Any], index: int) -> TaskTarget:
        account = report['instance_idx']
        rows = _owned(report, account)
        if (receipt['state'] in ACTIVE or receipt['state'] == 'unknown' or receipt['report_id'] != report['id']
                or type(index) is not int or not 0 <= index < len(receipt['tasks']) or index >= len(rows)):
            raise ValueError('当前回执没有可操作的任务')
        row, shown = rows[index], receipt['tasks'][index]
        if (shown['name'] != self.tools.task_name(row['app_id']) or shown['state'] != row['state']
                or shown['status'] != safe_reason(row['status'])):
            raise ValueError('任务明细与原报告不一致，请重新核对')
        return self._target(account, report['id'], index, row)

    def _summary(self, report: dict[str, Any]) -> dict[str, Any]:
        rows = _owned(report, report['instance_idx'])
        return {
            'title': self.tools.task_name(report['app_id']), 'request_id': '', 'report_id': report['id'],
            'state': summarize_outcome(report['state'], (row['state'] for row in rows)), 'phase': '',
            'status': safe_reason(report['status']) if len(rows) == len(report['tasks']) else '',
            'tasks': [self.tools.task_row(row) for row in rows[:MAX_ROWS]], 'total': len(rows),
        }

    def query(self, messages: list[dict[str, Any]], account: int, arguments: dict[str, Any],
              targets: TaskTargets) -> dict[str, Any]:
        """原会话和本机最近运行是两种显式来源，无记录时不会互相借用。"""
        self.tools.validate('get_task_followup', arguments)
        self.tools.account_name(account)
        if arguments.get('source') == 'latest_run':
            if 'request_id' in arguments:
                raise ValueError('查看本机最近运行时不能指定会话请求')
            reports = self._reports(account)
            if not reports:
                raise ValueError('当前账号没有可读取的运行报告')
            report = reports[0]
            receipt = self._summary(report)
        else:
            receipt = conversation_receipt(messages, arguments.get('request_id', ''))
            if receipt is None:
                raise ValueError('本会话没有对应的任务回执，请确认是否要查看本机最近一次运行')
            reports = self._reports(account) if receipt['report_id'] and receipt['state'] not in ACTIVE else []
            report = next((r for r in reports if r['id'] == receipt['report_id']), None)
        rows = []
        count = 0
        for index, item in enumerate(receipt['tasks']):
            view: dict[str, Any] = {'name': safe_reason(item['name']), 'state': item['state'],
                                    'status': safe_reason(item['status']), 'actions': []}
            rows.append(view)
            if not task_needs_attention(item['state'], item['status']):
                continue
            count += 1
            if report is None or receipt['state'] in ACTIVE:
                continue
            try:
                target = self._receipt_row(receipt, report, index)
                _, check = self._check(target, reports)
            except ValueError as error:
                view['current_reason'] = str(error)
                continue
            view['current_reason'] = _reason(check)
            if check.accepted or check.issues:
                action = 'retry_task_item' if check.accepted else 'open_task_settings'
                grant = (target, action)
                token = next((k for k, v in targets.items() if v == grant), None) or uuid4().hex
                targets[token] = grant
                view['target_id'] = token
                view['actions'] = [action]
        result = {
            'ok': True, 'request_id': receipt['request_id'], 'title': safe_reason(receipt['title']),
            'state': receipt['state'], 'phase': receipt['phase'], 'status': safe_reason(receipt['status']),
            'total': receipt['total'], 'tasks': rows, 'attention_count': count, 'truncated': len(rows) < receipt['total'],
        }
        if receipt['state'] not in ACTIVE and report is None:
            result['warning'] = '仅能查看原回执，无法核对运行报告，不能直接重试'
        return result

    def from_button(self, messages: list[dict[str, Any]], account: int, request_id: str,
                    index: int, action: str) -> ToolRequest:
        """按钮只携带当前回执身份和原始行号，不接收任务名、分组或路由。"""
        self.tools.account_name(account)
        receipt = conversation_receipt(messages, request_id) if request_id else None
        if receipt is None:
            raise ValueError('这条任务回执已失效，请刷新对话')
        reports = self._reports(account)
        report = next((r for r in reports if r['id'] == receipt['report_id']), None)
        if report is None:
            raise ValueError('无法核对原运行报告，请检查本机运行记录')
        target = self._receipt_row(receipt, report, index)
        return self._prepare(action, target, reports)

    def from_tool(self, account: int, action: str, arguments: dict[str, Any],
                  targets: TaskTargets) -> ToolRequest:
        self.tools.validate(action, arguments)
        grant = targets.get(arguments['target_id'])
        if not grant or grant[0].account != account or grant[1] != action:
            raise ValueError('目标或操作无效，请先重新查询本轮任务回执')
        return self._prepare(action, grant[0], self._reports(account))

    def _prepare(self, action: str, target: TaskTarget, reports: list[dict[str, Any]]) -> ToolRequest:
        if action not in TASK_ACTIONS:
            raise ValueError('无法识别这个任务操作')
        account_name = self.tools.account_name(target.account)
        _, check = self._check(target, reports)
        retry = action == 'retry_task_item'
        if not check.accepted and (retry or not check.issues):
            raise ValueError(_reason(check))
        name = self.tools.task_name(target.app_id)
        title = f'重试 {name}' if retry else f'打开{name}配置'
        detail = '只运行这一项，其他任务保持原状' if retry else '只打开配置页，不会自动修改或启动'
        details = f'{account_name} · {name}\n上次记录　{safe_reason(target.status) or "未提供原因"}\n{detail}'
        return ToolRequest(action, {}, target.account, title, details,
                           guard=(target, self.ctx.run_context.stop_generation))

    def execute(self, request: ToolRequest) -> dict[str, Any]:
        """读取最新报告，重试走报告页同一提交入口，打开配置绝不触发运行。"""
        self.tools.account_name(request.account)
        target, generation = request.guard
        if target.account != request.account or self.ctx.run_context.stop_generation != generation:
            raise ValueError('账号或运行状态已变化，请重新核对')
        row, check = self._check(target, self._reports(request.account))
        if request.name == 'open_task_settings':
            if not check.accepted and not check.issues:
                raise ValueError(_reason(check))
            issue = check.issues[0] if check.issues else ApplicationIssue('settings', '', target.app_id)
            if target.group_id != DEFAULT_GROUP_ID and issue.main_route == 'tasks_interface':
                raise ValueError('请在原应用组里修改这项配置，以免改到每日任务')
            if self.open_settings is None or not self.open_settings(issue):
                raise ValueError('无法打开这项配置，请在任务页检查')
            return {'ok': True, 'state': 'opened', 'message': '已打开配置页，没有修改设置或启动任务'}
        if request.name != 'retry_task_item' or not check.accepted:
            raise ValueError(_reason(check))
        result = retry_report_task(self.ctx, row, expected_stop_generation=generation)
        if not result.accepted:
            raise ValueError(_reason(result))
        return self.tools.track_run(request.account, result.future)
