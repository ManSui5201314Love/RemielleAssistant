"""聊天任务回执的有限数据格式。仅本地的运行入口可以创建，不接受模型组件。"""
from __future__ import annotations

import re
from typing import Any

MAX_ROWS = 60
STATES = {
    'accepted': '已受理', 'running': '运行中', 'completed': '已完成', 'partial': '部分完成',
    'stopped': '已停止', 'cancelled': '已取消', 'not_started': '未启动', 'failed': '运行失败',
    'skipped': '已跳过', 'interrupted': '已中断', 'unknown': '结果待核对',
}
PHASES = {'PREPARING': '准备中', 'RUNNING': '运行中', 'PAUSED': '已暂停',
          'STOPPING': '正在停止', 'FINALIZING': '收尾中'}
TASK_STATES = {
    'succeeded': '完成', 'failed': '失败', 'skipped': '跳过', 'blocked': '未执行',
    'running': '运行中', 'stopped': '已停止', 'disabled': '未启用', 'interrupted': '中断',
}
ACTIVE = frozenset({'accepted', 'running'})
ATTENTION = frozenset({'failed', 'skipped', 'blocked', 'stopped', 'interrupted'})
_PRIVATE = re.compile(
    r'(?i)(?:\bsk-[a-z0-9_-]{8,}|cookie|authorization|bearer\s|password|密钥|密码|'
    r'(?:token|api[_ -]?key|uid)\s*[=:：]|[a-z]:[\\/]|\\\\[^\\]+\\|https?://|/home/|/users/)')


def safe_reason(value: object) -> str:
    """异常有时包含路径和凭据，不直接放进模型上下文或会话。"""
    if not isinstance(value, str):
        return ''
    if _PRIVATE.search(value):
        return '说明含有本地或敏感信息，请在运行报告中核对'
    text = ' '.join(value.split())
    return text if len(text) <= 240 else text[:239] + '…'


def valid_receipt(value: object) -> bool:
    """外部会话文件中的损坏回执仅退回普通文本，不创建动作或链接。"""
    if not isinstance(value, dict) or set(value) != {
        'request_id', 'title', 'automatic', 'state', 'status', 'phase', 'report_id', 'tasks', 'total',
    }:
        return False
    if (not all(isinstance(value[key], str) and len(value[key]) <= size
                for key, size in (('request_id', 32), ('title', 100), ('state', 24),
                                  ('status', 240), ('phase', 16), ('report_id', 64)))
            or not re.fullmatch('[a-f0-9]{32}', value['request_id']) or not value['title'].strip()
            or type(value['automatic']) is not bool or value['state'] not in STATES
            or value['phase'] and (value['phase'] not in PHASES or value['state'] != 'running')
            or type(value['total']) is not int or not isinstance(value['tasks'], list)
            or not 0 <= value['total'] <= 1_000_000 or len(value['tasks']) != min(value['total'], MAX_ROWS)):
        return False
    return all(isinstance(row, dict) and set(row) == {'name', 'state', 'status'}
               and isinstance(row['state'], str) and row['state'] in TASK_STATES
               and isinstance(row['name'], str) and 0 < len(row['name']) <= 100
               and isinstance(row['status'], str) and len(row['status']) <= 240
               for row in value['tasks'])


def make_receipt(request_id: str, title: str, automatic: bool,
                 result: dict[str, Any]) -> dict[str, Any]:
    """回执只保留本次运行的展示字段，排除原始结果和账号凭据。"""
    rows = [{'name': row['name'][:100], 'state': row['state'], 'status': safe_reason(row['status'])}
            for row in result.get('tasks', [])[:MAX_ROWS]]
    receipt = {
        'request_id': request_id, 'title': title.strip()[:100] or '游戏任务', 'automatic': automatic,
        'state': result.get('state', 'unknown'), 'phase': result.get('phase', ''),
        'status': safe_reason(result.get('status') or result.get('error')),
        'report_id': result.get('report_id') or '', 'tasks': rows, 'total': result.get('total', len(rows)),
    }
    if not valid_receipt(receipt):
        raise ValueError('任务回执数据无效')
    return receipt


def receipt_text(receipt: dict[str, Any]) -> str:
    """用于纯文本、复制和旧界面回退。"""
    state = PHASES.get(receipt['phase'], STATES[receipt['state']])
    prefix = '自动同意 · ' if receipt['automatic'] else ''
    lines = [f'{prefix}{receipt["title"]} · {state}']
    if receipt['status']:
        lines.append(receipt['status'])
    for row in receipt['tasks']:
        lines.append(' · '.join(filter(None, (row['name'], TASK_STATES[row['state']], row['status']))))
    if receipt['total'] > len(receipt['tasks']):
        lines.append(f'仅显示前 {len(receipt["tasks"])} 项，完整记录见运行报告')
    return '\n'.join(lines)
