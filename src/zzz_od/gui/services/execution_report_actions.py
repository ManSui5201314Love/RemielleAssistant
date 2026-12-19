"""报告重试入口只核验条件并复用现有运行上下文。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from one_dragon.base.operation.application_run_record import AppRunRecord
from one_dragon.utils.log_utils import log


@dataclass
class ReportTaskAction:
    """accepted 表示允许或已经提交，不能当作运行完成。"""

    accepted: bool
    message: str
    future: Any = None
    issues: list[Any] = field(default_factory=list)


def _check(ctx: Any, task: Any) -> ReportTaskAction:
    if not isinstance(task, dict):
        return ReportTaskAction(False, '任务记录不存在或格式损坏')
    if not isinstance(task.get('state'), str):
        return ReportTaskAction(False, '任务状态格式损坏')
    if task.get('state') not in {'failed', 'blocked', 'skipped', 'stopped', 'interrupted'}:
        return ReportTaskAction(False, '该任务状态不允许重试')
    app, idx, group = task.get('app_id'), task.get('instance_idx'), task.get('group_id')
    if not isinstance(app, str) or not app.strip() or type(idx) is not int or not isinstance(group, str) or not group.strip():
        return ReportTaskAction(False, '任务记录缺少有效的应用、账号或应用组')
    if task.get('temporary_config'):
        return ReportTaskAction(False, '这项使用了临时配置，请在聊天里重新安排，避免改用常用计划')
    if app == 'one_dragon':
        return ReportTaskAction(False, '请逐项重试，不能从报告重新运行整组任务')
    if not ctx.ready_for_application:
        return ReportTaskAction(False, '应用尚未初始化完成')
    if ctx.current_instance_idx != idx or not any(item.idx == idx for item in ctx.one_dragon_config.instance_list):
        return ReportTaskAction(False, '请先切换到报告对应的现有账号')
    run = ctx.run_context
    if run.is_busy:
        return ReportTaskAction(False, '当前正在运行、准备或结束任务，请稍后重试')
    if not run.is_app_registered(app) or not run.is_app_standalone_available(app):
        return ReportTaskAction(False, '应用不存在或不支持单独运行')
    if group not in ctx.app_group_manager.get_group_list(idx):
        return ReportTaskAction(False, '报告对应的应用组已不存在')
    record = run.get_run_record(app, idx)
    if record is not None and record.run_status_under_now == AppRunRecord.STATUS_SUCCESS:
        return ReportTaskAction(False, '当前任务记录已经完成，无需重复运行')
    issues = run.get_application_issues(app, idx, group)
    if issues is None:
        return ReportTaskAction(False, '无法获取任务配置检查结果')
    if issues:
        return ReportTaskAction(False, '请先补全任务配置', issues=list(issues))
    return ReportTaskAction(True, '可以提交重试')


def inspect_report_task(ctx: Any, task: Any) -> ReportTaskAction:
    """即时检查报告任务，向界面提供明确的拒绝原因。"""
    try:
        return _check(ctx, task)
    except Exception as error:
        log.exception('检查报告任务重试条件失败')
        return ReportTaskAction(False, f'检查重试条件失败：{error}')


def retry_report_task(ctx: Any, task: Any, *, expected_stop_generation: int | None = None) -> ReportTaskAction:
    """再次检查并通过停止序号保护提交，绝不直接执行游戏逻辑。"""
    try:
        guard = ctx.run_context.stop_generation
        if expected_stop_generation is not None and expected_stop_generation != guard:
            return ReportTaskAction(False, '等待确认期间已经停止任务，请重新核对')
        result = _check(ctx, task)
        if not result.accepted:
            return result
        if (ctx.run_context.is_busy or ctx.current_instance_idx != task['instance_idx']
                or not ctx.ready_for_application or ctx.run_context.stop_generation != guard):
            return ReportTaskAction(False, '运行状态或账号已变化，请重新检查后重试')
        future = ctx.run_context.submit_application(
            task['app_id'], task['instance_idx'], task['group_id'], single_instance=True,
            expected_stop_generation=guard,
        )
        if future is None:
            return ReportTaskAction(False, '任务未被运行上下文接受，请检查当前状态')
        return ReportTaskAction(True, '重试已提交', future=future)
    except Exception as error:
        log.exception('提交报告任务重试失败')
        return ReportTaskAction(False, f'提交重试失败：{error}')
