from typing import ClassVar

from one_dragon.base.operation.application.application_group_config import (
    ApplicationGroupConfig,
)
from one_dragon.base.operation.application.application_selection import (
    active_selection,
    group_for_run,
)
from one_dragon.base.operation.application_base import Application
from one_dragon.base.operation.one_dragon_context import OneDragonContext
from one_dragon.base.operation.operation import Operation
from one_dragon.base.operation.operation_base import OperationResult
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
        self._skipped_apps: list[dict[str, str]] = []
        self._needs_recovery: bool = False

    @operation_node(name='获取应用组配置', is_start_node=True, screenshot_before_round=False)
    def get_group_config(self) -> OperationRoundResult:
        """
        找出需要运行的app
        """
        self._group_config = group_for_run(self.ctx, self.ctx.current_instance_idx, self._group_id)
        if self._group_config is None:
            return self.round_fail(status=f"未找到应用组 {self._group_id}")

        self._current_app_idx = 0
        self._fail_app_idx_list.clear()
        self._failed_apps.clear()
        self._skipped_apps.clear()
        self._needs_recovery = False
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
            self.ctx.run_context.record_task_result(config_item.app_id, 'disabled', '任务未启用', self._group_id)
            return self.round_success(status=f'应用未启用 {config_item.app_id}')
        old_group_id = self.ctx.run_context.current_group_id
        old_app_id = self.ctx.run_context.current_app_id
        app_name = config_item.app_id
        started = False
        try:
            if self.ctx.run_context.is_app_registered(config_item.app_id):
                app_name = self.ctx.run_context.get_application_name(config_item.app_id)
            selection = active_selection(self.ctx)
            if selection is not None and (reason := dict(selection.skipped).get(config_item.app_id)):
                # 用户明确接受跳过的任务，运行期间即使补齐配置或跨过刷新点也不能自行启用。
                if reason != '本周期已完成':
                    self._skipped_apps.append({'app_id': config_item.app_id, 'app_name': app_name, 'status': reason})
                self.ctx.run_context.record_task_result(config_item.app_id, 'skipped', reason, self._group_id)
                return self.round_success(status=GroupApplication.STATUS_NEXT)
            run_record = self.ctx.run_context.get_run_record(config_item.app_id, self.ctx.current_instance_idx)
            if run_record is not None:
                run_record.check_and_update_status()
                if run_record.is_done:
                    self.ctx.run_context.record_task_result(config_item.app_id, 'skipped', '本周期已完成', self._group_id)
                    return self.round_success(status=f'应用已完成 {app_name}')
            issues = self.ctx.run_context.get_application_issues(config_item.app_id, self.ctx.current_instance_idx, self._group_id)
            if issues:
                status = '；'.join(item.message for item in issues)
                if all(item.can_skip_task for item in issues):
                    self._skipped_apps.append({'app_id': config_item.app_id, 'app_name': app_name, 'status': status})
                    log.warning('账号 %s 应用组 %s 跳过未配置任务 %s（%s）：%s',
                                self.ctx.current_instance_idx, self._group_id, app_name, config_item.app_id, status)
                    self.ctx.run_context.record_task_result(config_item.app_id, 'skipped', status, self._group_id)
                else:
                    self._record_failure(config_item.app_id, app_name, status)
                    self.ctx.run_context.record_task_result(config_item.app_id, 'blocked', status, self._group_id)
                return self.round_success(status=GroupApplication.STATUS_NEXT)
            if self._needs_recovery:
                try:
                    recovery = self.ctx.run_context.recover_for_next_application(config_item.app_id)
                except Exception as exc:
                    log.exception('恢复游戏界面异常')
                    recovery = OperationResult(False, f'恢复异常：{exc}')
                if not recovery.success:
                    status = f'前项失败后无法恢复游戏界面：{recovery.status or "恢复失败"}'
                    for item in self._group_config.app_list[self._current_app_idx - 1:]:
                        if item.enabled:
                            self.ctx.run_context.record_task_result(item.app_id, 'blocked', status, self._group_id)
                    return self.round_fail(status, data={
                        'failed_apps': self._failed_apps.copy(), 'recovery_failed': True,
                        **({'skipped_apps': self._skipped_apps.copy()} if self._skipped_apps else {}),
                    })
                self._needs_recovery = False
            if self.ctx.run_context.is_stop_requested:
                return self.round_fail('人工结束')
            app = self.ctx.run_context.get_application(
                app_id=config_item.app_id,
                instance_idx=self.ctx.current_instance_idx,
                group_id=self._group_id,
            )
            if app is None:
                self._record_failure(config_item.app_id, app_name, '未找到应用')
                self.ctx.run_context.record_task_result(config_item.app_id, 'failed', '未找到应用', self._group_id)
                return self.round_success(status=GroupApplication.STATUS_NEXT)
            app_name = app.op_name
            self.ctx.run_context.current_group_id = self._group_id
            self.ctx.run_context.current_app_id = app.app_id
            self.ctx.run_context.record_task_result(app.app_id, 'running', group_id=self._group_id)
            started = True
            app_result = app.execute()
            nested_skips = app_result.data.get('skipped_apps', []) if isinstance(app_result.data, dict) else []
            if isinstance(nested_skips, list):
                for item in nested_skips:
                    if (isinstance(item, dict) and all(isinstance(item.get(key), str) and item[key]
                                                     for key in ('app_id', 'app_name', 'status'))):
                        entry = {key: item[key] for key in ('app_id', 'app_name', 'status')}
                        if entry not in self._skipped_apps:
                            self._skipped_apps.append(entry)
                    else:
                        log.warning('应用 %s 的子流程跳过说明无效，保留实际执行结果', app_name)
            else:
                log.warning('应用 %s 的子流程跳过列表无效，保留实际执行结果', app_name)
            state = 'stopped' if self.ctx.run_context.is_context_stop else ('succeeded' if app_result.success else 'failed')
            self.ctx.run_context.record_task_result(app.app_id, state, app_result.status or '', self._group_id)
            if not app_result.success:
                self._record_failure(app.app_id, app_name, app_result.status or '执行失败')
                self._needs_recovery = True
        except Exception as exc:
            log.exception('应用 %s 执行异常', app_name)
            self._record_failure(config_item.app_id, app_name, f'{type(exc).__name__}: {exc}')
            self.ctx.run_context.record_task_result(config_item.app_id, 'failed', f'{type(exc).__name__}: {exc}', self._group_id)
            self._needs_recovery = self._needs_recovery or started
        finally:
            self.ctx.run_context.current_group_id = old_group_id
            self.ctx.run_context.current_app_id = old_app_id

        return self.round_success(status=GroupApplication.STATUS_NEXT)

    def _record_failure(self, app_id: str, app_name: str, status: str) -> None:
        """记录失败原因，同时继续执行应用组中其余任务。"""
        self._fail_app_idx_list.append(self._current_app_idx - 1)
        self._failed_apps.append({'app_id': app_id, 'app_name': app_name, 'status': status})
        log.error('账号 %s 应用组 %s 任务 %s（%s）失败：%s',
                  self.ctx.current_instance_idx, self._group_id, app_name, app_id, status)

    @node_from(from_name='执行应用', status=STATUS_ALL_DONE)
    @operation_node(name='所有应用完成后', screenshot_before_round=False)
    def after_all_done(self) -> OperationRoundResult:
        skipped = {'skipped_apps': self._skipped_apps.copy()} if self._skipped_apps else {}
        if self._failed_apps:
            names = '、'.join(f'{item["app_name"]}（{item["status"]}）' for item in self._failed_apps)
            return self.round_fail(
                status=f'{len(self._failed_apps)} 项任务失败：{names}',
                data={'failed_apps': self._failed_apps.copy(), **skipped},
            )
        if self._skipped_apps:
            names = '、'.join(f'{item["app_name"]}（{item["status"]}）' for item in self._skipped_apps)
            return self.round_success(status=f'全部结束；跳过 {len(self._skipped_apps)} 项未配置任务：{names}', data=skipped)
        return self.round_success(status=GroupApplication.STATUS_ALL_DONE)
