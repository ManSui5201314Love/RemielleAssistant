from typing import ClassVar

from one_dragon.base.operation.application.application_group_config import (
    ApplicationGroupConfig,
)
from one_dragon.base.operation.application_base import Application
from one_dragon.base.operation.one_dragon_context import OneDragonContext
from one_dragon.base.operation.operation import Operation
from one_dragon.base.operation.operation_edge import node_from
from one_dragon.base.operation.operation_node import operation_node
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from one_dragon.utils.i18_utils import gt
from one_dragon.utils.log_utils import log


class GroupApplication(Application):

    STATUS_ALL_DONE: ClassVar[str] = '全部结束'
    STATUS_NEXT: ClassVar[str] = '下一个'

    def __init__(
        self,
        ctx: OneDragonContext,
        group_id: str,
        op_to_enter_game: Operation | None = None,
    ) -> None:
        Application.__init__(
            self,
            ctx=ctx,
            app_id=f'group_{group_id}',
            op_name=f'{gt("执行应用组")} {group_id}',
            op_to_enter_game=op_to_enter_game,
            use_factory_run_record=False,
        )
        self._group_id: str = group_id

        self._group_config: ApplicationGroupConfig | None = None
        self._current_app_idx: int = 0  # 当前运行的app 下标
        self._fail_app_idx_list: list[int] = []  # 失败的app下标 未实现重试功能
        self._failed_apps: list[dict[str, str]] = []

    @operation_node(name='获取应用组配置', is_start_node=True, screenshot_before_round=False)
    def get_group_config(self) -> OperationRoundResult:
        """
        找出需要运行的app
        """
        self._group_config = self.ctx.app_group_manager.get_group_config(
            instance_idx=self.ctx.current_instance_idx,
            group_id=self._group_id,
        )
        if self._group_config is None:
            return self.round_fail(status=f"未找到应用组 {self._group_id}")

        self._current_app_idx = 0
        self._fail_app_idx_list.clear()
        self._failed_apps.clear()
        return self.round_success()

    @node_from(from_name='获取应用组配置')
    @node_from(from_name='执行应用')  # STATUS_ALL_DONE 以外的情况，都需要继续循环
    @operation_node(name='执行应用', screenshot_before_round=False)
    def run_app(self) -> OperationRoundResult:
        """
        运行任务
        :return:
        """

        if self._current_app_idx < 0 or self._current_app_idx >= len(self._group_config.app_list):
            return self.round_success(status=GroupApplication.STATUS_ALL_DONE)

        config_item = self._group_config.app_list[self._current_app_idx]
        self._current_app_idx += 1
        if not config_item.enabled:
            return self.round_success(status=f'应用未启用 {config_item.app_id}')
        old_group_id = self.ctx.run_context.current_group_id
        old_app_id = self.ctx.run_context.current_app_id
        app_name = config_item.app_id
        try:
            app = self.ctx.run_context.get_application(
                app_id=config_item.app_id,
                instance_idx=self.ctx.current_instance_idx,
                group_id=self._group_id,
            )
            if app is None:
                self._record_failure(config_item.app_id, app_name, '未找到应用')
                return self.round_success(status=GroupApplication.STATUS_NEXT)
            app_name = app.op_name
            run_record = self.ctx.run_context.get_run_record(
                app_id=app.app_id,
                instance_idx=self.ctx.current_instance_idx,
            )
            # 每日任务可按记录跳过；没有运行记录的应用仍正常执行。
            if run_record is not None:
                run_record.check_and_update_status()
                if run_record.is_done:
                    return self.round_success(status=f'应用已完成 {app_name}')

            self.ctx.run_context.current_group_id = self._group_id
            self.ctx.run_context.current_app_id = app.app_id
            app_result = app.execute()
            if not app_result.success:
                self._record_failure(app.app_id, app_name, app_result.status or '执行失败')
        except Exception as exc:
            log.exception('应用 %s 执行异常', app_name)
            self._record_failure(config_item.app_id, app_name, f'{type(exc).__name__}: {exc}')
        finally:
            self.ctx.run_context.current_group_id = old_group_id
            self.ctx.run_context.current_app_id = old_app_id

        return self.round_success(status=GroupApplication.STATUS_NEXT)

    def _record_failure(self, app_id: str, app_name: str, status: str) -> None:
        """记录失败原因，同时继续执行应用组中其余任务。"""
        self._fail_app_idx_list.append(self._current_app_idx - 1)
        self._failed_apps.append({'app_id': app_id, 'app_name': app_name, 'status': status})

    @node_from(from_name='执行应用', status=STATUS_ALL_DONE)
    @operation_node(name='所有应用完成后', screenshot_before_round=False)
    def after_all_done(self) -> OperationRoundResult:
        if self._failed_apps:
            names = '、'.join(item['app_name'] for item in self._failed_apps)
            return self.round_fail(
                status=f'{len(self._failed_apps)} 项任务失败：{names}',
                data={'failed_apps': self._failed_apps.copy()},
            )
        return self.round_success(status=GroupApplication.STATUS_ALL_DONE)
