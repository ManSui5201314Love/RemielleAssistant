"""工具过程的有限展示字段，不包含模型推理或原始账号快照。"""
from __future__ import annotations

from typing import Any

TOOL_TITLES: dict[str, str] = {
    'desktop_list': '浏览文件夹', 'desktop_read': '读取文本', 'desktop_create': '新建文件',
    'desktop_mkdir': '新建文件夹', 'desktop_edit': '修改文本', 'desktop_move': '移动或重命名文件',
    'desktop_delete': '永久删除文件', 'desktop_launch': '打开程序',
    'get_account_state': '查看账号状态', 'get_run_result': '核对运行结果',
    'get_task_options': '核对日常与副本', 'draft_task_plan': '整理本次清单',
    'list_tasks': '查找可用任务', 'list_schedules': '查看定时计划',
    'get_task_followup': '核对任务进度与原因', 'open_task_settings': '打开任务配置', 'retry_task_item': '重试单项任务',
    'get_execution_history': '查看执行记录', 'start_task': '启动任务',
    'control_task': '调整运行状态', 'save_schedule': '保存定时计划',
    'delete_schedule': '删除定时计划', 'ask_user_question': '向你提问',
    'web_search': '搜索公开资料', 'read_web_page': '阅读网页',
    'get_miyoushe_account': '查看米游社绑定', 'get_miyoushe_notes': '查询米游社便笺',
    'get_miyoushe_dashboard': '查询米游社游戏档案',
    'show_diagram': '展示交互讲解',
    'render_ui': '展示交互内容',
    'search_memories': '回想长期记忆', 'remember_memory': '记住你的偏好', 'forget_memory': '整理需要遗忘的记忆',
}
STEP_STATES: set[str] = {'running', 'waiting', 'complete', 'failed', 'declined', 'skipped', 'cancelled', 'accepted'}


def result_summary(result: dict[str, Any], name: str = '') -> tuple[str, str]:
    """自动授权只标记授权来源，不改变工具真实的完成或失败状态。"""
    state, detail = _result_summary(result, name)
    return state, (f'自动同意 · {detail}' if result.get('approval') == 'automatic' else detail)[:500]


def _result_summary(result: dict[str, Any], name: str) -> tuple[str, str]:
    """受理与完成分开；拒绝、跳过和错误保留真实状态。"""
    state = result.get('state')
    if name == 'get_task_followup' and result.get('ok'):
        if state in {'running', 'accepted'}:
            return 'complete', '已查到请求，仍在等待最终结果'
        if result.get('warning'):
            return 'complete', str(result['warning'])[:200]
        return 'complete', f"已核对 {result['total']} 项，{result['attention_count']} 项待处理"
    if name == 'open_task_settings' and result.get('ok'):
        return 'complete', '已打开配置，没有修改设置'
    if state == 'accepted':
        return 'accepted', '提交时尚未完成，实际结果见对应任务记录'
    if name == 'get_run_result' and state in {'partial', 'skipped', 'not_started'}:
        return ('skipped' if state == 'skipped' else 'complete'), {
            'partial': '任务仅部分完成，请查看逐项原因', 'skipped': '本次任务已跳过', 'not_started': '任务未能启动',
        }[state]
    if state in {'declined', 'skipped', 'cancelled'} or (state == 'expired' and name not in {
            'get_miyoushe_account', 'get_miyoushe_notes', 'get_miyoushe_dashboard'}):
        return ('cancelled' if state == 'expired' else state), {
            'declined': '你未确认，此操作没有执行', 'skipped': '你跳过了这个问题',
            'cancelled': '本次调用已取消', 'expired': '等待已超时，没有执行操作',
        }[state]
    if result.get('ok') is False or state in {'failed', 'not_applied', 'error'}:
        detail = result.get('error') or result.get('message') or '调用失败，请检查对应功能页'
        return 'failed', str(detail)[:500]
    if name == 'show_diagram':
        return 'complete', '图示已展示；点选只切换讲解，不执行任务'
    if name == 'render_ui':
        return 'complete', '交互内容已展示；本地切换与计算不会执行游戏操作'
    if name == 'get_task_options' and result.get('ok'):
        return 'complete', f"可选 {len(result['tasks'])} 项，匹配 {len(result['missions'])} 个副本"
    if name in {'list_tasks', 'list_schedules', 'get_execution_history'} and isinstance(result.get('items'), list):
        total = result.get('total', len(result['items']))
        return 'complete', f'已读取 {len(result["items"])} / {total} 条本地记录'[:500]
    if name == 'web_search' and isinstance(result.get('results'), list):
        return 'complete', f'找到 {len(result["results"])} 条公开来源' if result['results'] else '未找到相关来源，不能据此判断事实不存在'
    if name == 'read_web_page' and isinstance(result.get('content'), str):
        return 'complete', f'已读取 {len(result["content"].splitlines())} 行网页正文（全页 {result.get("total_lines", "未知")} 行）'[:500]
    if name == 'ask_user_question' and state == 'answered':
        return 'complete', f'你的回答：{result.get("answer", "已提交")}；尚未授权执行操作'[:500]
    if name == 'get_miyoushe_account':
        if state == 'role_required':
            return 'complete', '已扫码，请在米游社面板选择当前账号对应的角色'
        if state == 'no_roles':
            return 'complete', '已登录，未找到绝区零角色'
        role = result.get('selected_role') or {}
        return 'complete', f'本机绑定：{role.get("nickname", "未选角色")}；登录有效性尚未实时核验'[:500]
    if name == 'get_miyoushe_notes' and isinstance(result.get('energy'), dict):
        energy = result['energy']
        return 'complete', f'米游社电量 {energy.get("current", "未知")} / {energy.get("maximum", "未知")} · {"60 秒内缓存" if result.get("cached") else "接口快照"}'[:500]
    if name == 'get_miyoushe_dashboard':
        sections = result.get('sections', {})
        completed = sum(bool(section.get('ok')) for section in sections.values())
        return 'complete', f'已读取 {completed} / {len(sections)} 类游戏档案' + (
            '，部分数据查询失败' if result.get('partial') else '') + '；调频以本轮同步范围为准'
    if name == 'get_run_result' and state:
        return 'complete', {'running': '任务仍在运行，尚未完成', 'completed': '任务已完成',
                            'stopped': '任务已停止', 'interrupted': '任务已中断'}.get(state, '已核对运行状态')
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
