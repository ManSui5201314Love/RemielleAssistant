from __future__ import annotations

from typing import TYPE_CHECKING

from one_dragon.base.operation.operation_node import operation_node
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from one_dragon.utils.i18_utils import gt
from zzz_od.context.zzz_context import ZContext
from zzz_od.operation.zzz_operation import ZOperation

if TYPE_CHECKING:
    from one_dragon.base.operation.operation import Operation


def detect_normal_world(operation: Operation) -> str | None:
    """用调用方已有截图检查大世界，不把尚在加载当成一次执行失败。"""
    world_screens = ['大世界-普通', '大世界-勘域']
    current = operation.check_and_update_current_screen(
        operation.last_screenshot, screen_name_list=world_screens,
    )
    if current in world_screens:
        return current
    result = operation.round_by_find_area_binary(operation.last_screenshot, '大世界', '信息')
    if result.is_success:
        return result.status
    result = operation.round_by_find_area(operation.last_screenshot, '大世界', '星期')
    return result.status if result.is_success else None


class WaitNormalWorld(ZOperation):

    def __init__(self, ctx: ZContext, check_once: bool = False):
        """
        等待大世界画面的加载 有超时时间的设置
        :param ctx:
        :param check_once: 只检测一次，直接返回上级
        """
        self.check_once = check_once
        ZOperation.__init__(self, ctx,
                            op_name=gt('等待大世界画面')
                            )

    @operation_node(name='画面识别', is_start_node=True, node_max_retry_times=60)
    def check_screen(self) -> OperationRoundResult:
        """
        识别游戏画面
        :return:
        """
        current = detect_normal_world(self)
        if current is not None:
            return self.round_success(current)

        # 只检测一次直接返回
        if self.check_once:
            return self.round_fail('未到达大世界')

        return self.round_retry('未到达大世界', wait=1)
