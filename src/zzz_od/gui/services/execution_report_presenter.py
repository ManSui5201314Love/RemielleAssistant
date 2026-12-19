"""将已有执行报告转换为易读数据，不读取文件或发起任务。"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime
from typing import Any

STATE_LABELS: dict[str, str] = {
    'running': '运行中', 'succeeded': '已完成', 'failed': '失败',
    'blocked': '未执行', 'disabled': '未启用', 'skipped': '已跳过',
    'stopped': '已停止', 'interrupted': '意外中断',
}
RETRY_STATES: frozenset[str] = frozenset({'failed', 'blocked', 'skipped', 'stopped', 'interrupted'})


def task_needs_attention(state: str, status: str) -> bool:
    """本周期已完成属于正常跳过，保留记录但不提示处理。"""
    return state in RETRY_STATES and not (state == 'skipped' and status == '本周期已完成')


def _name(names: Mapping[Any, str] | None, identity: Any, fallback: str) -> str:
    """名称只来自调用方提供的映射，不把技术编号作为名称。"""
    if names is None or not isinstance(identity, str | int):
        return fallback
    value = names.get(identity)
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def _time(value: Any) -> datetime | None:
    """损坏或缺失的时间只影响显示，不修改原报告。"""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _duration(started_at: Any, finished_at: Any) -> str:
    if finished_at is None or finished_at == '':
        return '尚未结束'
    start, finish = _time(started_at), _time(finished_at)
    if start is None or finish is None:
        return '未知'
    try:
        seconds = (finish - start).total_seconds()
    except TypeError:
        return '未知'
    if seconds < 0:
        return '未知'
    remaining = int(seconds)
    parts: list[str] = []
    for size, unit in ((86400, '天'), (3600, '小时'), (60, '分'), (1, '秒')):
        value, remaining = divmod(remaining, size)
        if value:
            parts.append(f'{value} {unit}')
    return ' '.join(parts) or '0 秒'


def _title(state: Any, counts: Mapping[str, int]) -> str:
    if state == 'completed':
        if counts.get('failed'):
            return '运行失败'
        if len(counts) > 1 and set(counts) <= {'blocked', 'skipped', 'disabled'}:
            return '本轮任务均未执行'
        if counts.get('blocked'):
            return '本轮任务均未执行' if len(counts) == 1 else '运行完成，部分任务未执行'
        if counts.get('skipped'):
            return '本轮任务均已跳过' if len(counts) == 1 else '运行完成，部分任务已跳过'
        if counts.get('stopped') or counts.get('interrupted'):
            return '运行完成，部分任务未完成'
        if any(key not in {'succeeded', 'disabled'} for key in counts):
            return '运行完成，部分任务状态待核对'
        if counts.get('disabled'):
            return '本轮任务均未启用' if len(counts) == 1 else '运行完成，部分任务未启用'
        return '运行已完成'
    return {
        'failed': '运行失败', 'stopped': '运行已停止', 'running': '正在运行',
        'not_started': '任务未启动', 'interrupted': '运行意外中断',
    }.get(state if isinstance(state, str) else '', '运行结果未知')


def build_report_view(report: dict[str, Any], task_names: Mapping[str, str] | None = None,
                      account_names: Mapping[int, str] | None = None) -> dict[str, Any]:
    """保留逐项原字段副本；retryable 仅为候选，执行前仍需重新核验。"""
    tasks: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    for original in report.get('tasks', []):
        task = deepcopy(original)
        state = task.get('state')
        state = state if isinstance(state, str) else 'unknown'
        counts[state] += 1
        task.update(name=_name(task_names, task.get('app_id'), '未知任务'),
                    account_name=_name(account_names, task.get('instance_idx'), '未知账号'),
                    state_label=STATE_LABELS.get(state, '状态未知'), retryable=state in RETRY_STATES)
        tasks.append(task)
    title = _title(report.get('state'), counts)
    summary = '、'.join(f'{STATE_LABELS.get(state, "状态未知")} {count} 项' for state, count in counts.items())
    summary = f'{summary}。' if summary else '本轮没有逐项执行记录。'
    duration = _duration(report.get('started_at'), report.get('finished_at'))
    start, finish = _time(report.get('started_at')), _time(report.get('finished_at'))
    finish_text = (finish.isoformat(sep=' ', timespec='seconds') if finish else
                   '尚未结束' if duration == '尚未结束' else '未知')
    status = report.get('status')
    lines = [title, summary,
             f'入口：{_name(task_names, report.get("app_id"), "未知任务")} · {_name(account_names, report.get("instance_idx"), "未知账号")}',
             f'开始：{start.isoformat(sep=" ", timespec="seconds") if start else "未知"}',
             f'结束：{finish_text}', f'耗时：{duration}',
             f'结果说明：{status if isinstance(status, str) and status else "未提供汇总说明"}', '']
    # 信息可能跨行。保存标题所在的文本块，避免同名任务定位到第一条。
    block = sum(1 + line.count('\n') for line in lines)
    for task in tasks:
        task['title_block'] = block
        status = task.get('status')
        section = [f'{task["name"]} · {task["account_name"]} · {task["state_label"]}',
                   status if isinstance(status, str) and status else '未提供原因', '']
        lines.extend(section)
        block += sum(1 + line.count('\n') for line in section)
    return {'title': title, 'summary': summary, 'duration': duration,
            'lines': '\n'.join(lines), 'tasks': tasks, 'counts': dict(counts)}
