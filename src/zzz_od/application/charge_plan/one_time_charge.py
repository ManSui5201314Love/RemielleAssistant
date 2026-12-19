"""单次刷本配置。沿用副本和战斗回调，只把进度放在当前执行上下文。"""
from __future__ import annotations

from dataclasses import replace

from one_dragon.base.config.yaml_operator import YamlOperator
from zzz_od.application.charge_plan.charge_plan_config import (
    ChargePlanConfig,
    ChargePlanItem,
)


class OneTimeCharge(ChargePlanConfig):
    """无配置文件、无循环、无自动补电，最多执行 99 次。"""

    def __init__(self, item: ChargePlanItem, times: int, until_empty: bool = False) -> None:
        if type(times) is not int or not 1 <= times <= 99 or type(until_empty) is not bool:
            raise ValueError('本次刷本次数应为 1 至 99 的整数')
        YamlOperator.__init__(self, file_path=None)
        self.data = {'loop': False, 'daily_reset_plan_times': False}
        self.until_empty = until_empty
        self.plan_list = [replace(item, plan_id=None, run_times=0, skipped=False, plan_times=99 if until_empty else times)]

    def progress(self) -> tuple[bool, str]:
        """即使成功返回街区，未达到指定次数或战斗失败也不能报完成。"""
        item = self.plan_list[0]
        count = f'{item.run_times} 次' if self.until_empty else f'{item.run_times}/{item.plan_times} 次'
        ok = not item.skipped and (item.run_times > 0 if self.until_empty else item.run_times >= item.plan_times)
        return ok, f'本次刷本 {count}'
