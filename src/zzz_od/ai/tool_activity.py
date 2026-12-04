"""工具过程的有限展示字段，不包含模型推理或原始账号快照。"""
from __future__ import annotations

from typing import Any

TOOL_TITLES: dict[str, str] = {
    'get_account_state': '查看账号状态', 'get_run_result': '核对运行结果',
    'list_tasks': '查找可用任务', 'list_schedules': '查看定时计划',
    'get_execution_history': '查看执行记录', 'start_task': '启动任务',
    'control_task': '调整运行状态', 'save_schedule': '保存定时计划',
    'delete_schedule': '删除定时计划', 'ask_user_question': '向你提问',
    'web_search': '搜索公开资料', 'read_web_page': '阅读网页',
}
STEP_STATES: set[str] = {'running', 'waiting', 'complete', 'failed', 'declined', 'skipped', 'cancelled', 'accepted'}


def result_summary(result: dict[str, Any]) -> tuple[str, str]:
    """受理与完成分开；拒绝、跳过和错误保留真实状态。"""
    state = result.get('state')
    if state == 'accepted':
        return 'accepted', '请求已受理，游戏任务尚未报告完成'
    if state in {'declined', 'skipped', 'cancelled', 'expired'}:
        return ('cancelled' if state == 'expired' else state), {
            'declined': '你未确认，此操作没有执行', 'skipped': '你跳过了这个问题',
            'cancelled': '本次调用已取消', 'expired': '等待已超时，没有执行操作',
        }[state]
    if result.get('ok') is False or state in {'failed', 'not_applied', 'error'}:
        detail = result.get('error') or result.get('message') or '调用失败，请检查对应功能页'
        return 'failed', str(detail)[:500]
    detail = result.get('message')
    return 'complete', (str(detail)[:500] if detail else '已取得结果')


def validate_steps(steps: Any) -> None:
    """历史过程也属于外部输入，不允许无界文本或未知结构进入界面。"""
    if not isinstance(steps, list) or len(steps) > 24:
        raise ValueError('工具过程格式无效')
    seen: set[str] = set()
    for step in steps:
        if (not isinstance(step, dict)
                or not {'id', 'name', 'title', 'state', 'detail'} <= set(step)
                or set(step) - {'id', 'name', 'title', 'state', 'detail', 'commentary'}
                or not isinstance(step.get('name'), str) or step['name'] not in TOOL_TITLES
                or not isinstance(step.get('state'), str) or step['state'] not in STEP_STATES
                or any(not isinstance(step[key], str) or len(step[key]) > limit
                       for key, limit in (('id', 64), ('title', 100), ('detail', 500)))
                or not isinstance(step.get('commentary', ''), str) or len(step.get('commentary', '')) > 120_000
                or not step['id'] or step['id'] in seen):
            raise ValueError('工具过程格式无效')
        seen.add(step['id'])
