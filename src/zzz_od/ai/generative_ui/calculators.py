"""预定义计算模板，模型不能提供表达式或可执行代码。"""
from __future__ import annotations

import math
from typing import Any

from zzz_od.ai.generative_ui.schema import REGISTRY
from zzz_od.ai.generative_ui.validator import validate

INPUT_LABELS: dict[str, str] = {
    'current': '当前电量', 'maximum': '目标电量', 'minutes_per_point': '每点恢复分钟',
    'currency': '可用菲林', 'cost_per_pull': '每次消耗菲林', 'tickets': '已有调频凭证',
    'owned': '已拥有材料', 'required': '目标材料', 'per_run': '每次获得材料', 'cost_per_run': '每次消耗电量',
    'tasks': '任务次数', 'minutes_each': '每次耗时（分钟）', 'break_minutes': '两次间隔（分钟）',
}


def calculate(template: str, values: dict[str, Any], unit: str = 'default') -> dict[str, Any]:
    """所有运算有限且可解释；参数是用户可调整的假设，不冒充实时游戏规则。"""
    validate({'template': template, 'values': values}, REGISTRY['calculator'].props)
    if not isinstance(unit, str) or unit not in {'default', 'hours'}:
        raise ValueError('结果单位无效')
    if template == 'energy_recovery':
        value = max(0, values['maximum'] - values['current']) * values['minutes_per_point']
        formula, output_unit = 'max(目标电量 − 当前电量, 0) × 每点恢复分钟', '分钟'
    elif template == 'pull_budget':
        value = math.floor(values['currency'] / values['cost_per_pull']) + math.floor(values['tickets'])
        formula, output_unit = '向下取整(可用菲林 ÷ 每次消耗菲林) + 已有凭证', '次'
    elif template == 'resource_cost':
        value = math.ceil(max(0, values['required'] - values['owned']) / values['per_run']) * values['cost_per_run']
        formula, output_unit = '向上取整(max(目标材料 − 已拥有, 0) ÷ 每次获得) × 每次消耗', '电量'
    else:
        value = math.floor(values['tasks']) * values['minutes_each'] + max(0, math.floor(values['tasks']) - 1) * values['break_minutes']
        formula, output_unit = '任务次数 × 每次耗时 + max(任务次数 − 1, 0) × 间隔', '分钟'
    if unit == 'hours':
        if output_unit != '分钟':
            raise ValueError('此计算模板不支持小时单位')
        value, output_unit = value / 60, '小时'
    return {'value': value, 'unit': output_unit, 'formula': formula,
            'assumptions': '按当前输入估算；实际消耗、掉落与恢复规则以游戏为准，不预测调频结果。'}
