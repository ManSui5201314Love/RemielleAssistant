"""任务配置准入：复用工厂配置，不创建应用、模型或控制器。"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from one_dragon.base.operation.application.application_preparation import (
    ApplicationIssue,
)
from one_dragon.utils import os_utils, yolo_config_utils

if TYPE_CHECKING:
    from zzz_od.context.zzz_context import ZContext


class TaskPreparation:
    """按任务的真实依赖检查；无参数任务不制造空设置页。"""

    COMBAT_TASKS = frozenset({
        'charge_plan', 'notorious_hunt', 'shiyu_defense', 'lost_void',
        'withered_domain', 'hollow_eval_speed', 'intel_board', 'world_patrol',
        'auto_battle', 'dodge_assistant',
    })
    STEPS: dict[str, str] = {
        'charge_plan': '选择体力计划 → 选择副本与次数 → 使用当前队伍或预备编队 → 自动战斗',
        'notorious_hunt': '添加恶名狩猎计划 → 选择目标与编队 → 按现有免费次数策略挑战',
        'shiyu_defense': '扫描游戏内预备编队 → 按弱点自动配队 → 分阶段自动战斗 → 领取奖励',
        'lost_void': '选择挑战方案 → 按方案选择队伍、武备与路线 → 战斗与结算',
        'withered_domain': '选择挑战方案与目标 → 格子探索与事件 → 战斗与结算',
        'hollow_eval_speed': '选择战斗脚本与目标 → 零号业绩挑战 → 结算',
        'world_patrol': '读取路线（留空使用全部路线） → 传送与巡逻 → 按路线战斗',
        'intel_board': '读取作战与编队设置 → 挑战调查任务 → 结算',
        'email': '打开邮件 → 领取可领取附件 → 返回',
        'scratch_card': '前往报刊亭 → 刮刮卡 → 领取奖励',
        'engagement_reward': '打开活跃度页面 → 领取已达成奖励',
        'city_fund': '检查丽都城募 → 领取已达成任务与等级奖励',
    }

    def __init__(
        self, ctx: ZContext, config_root: Path | None = None,
        model_exists: Callable[[str, str], bool] | None = None,
    ) -> None:
        self.ctx: ZContext = ctx
        self.config_root: Path = config_root or Path(os_utils.get_work_dir()) / 'config'
        self.model_exists: Callable[[str, str], bool] = model_exists or yolo_config_utils.is_model_existed

    def check(self, app_id: str, instance_idx: int, group_id: str) -> list[ApplicationIssue]:
        """返回可定位的缺项，不下载模型、不替用户生成消耗计划。"""
        issues: list[ApplicationIssue] = []

        def issue(code: str, message: str, route: str = 'tasks_interface', sub: str | None = None) -> None:
            issues.append(ApplicationIssue(code, message, app_id, route, sub))

        try:
            current_idx = getattr(self.ctx, 'current_instance_idx', None)
            if isinstance(current_idx, int) and current_idx != instance_idx:
                issue('account_mismatch', '当前账户已切换，请刷新页面后重新运行', 'app_accounts_interface')
                return issues
            if not self.ctx.game_account_config.game_path:
                issue('game_path', '当前账号还没设置游戏路径', 'app_accounts_interface', 'setting_instance_interface')
            if app_id == 'daily_signin':
                config = self.ctx.run_context.get_config(app_id, instance_idx, group_id)
                selected = config.selected_sign
                if not isinstance(selected, str) or not selected or not self.ctx.run_context.is_app_registered(selected):
                    issue('missing_selection', '尚未选择有效的签到商店，请在每日签到设置中选择')
                return issues
            if app_id not in self.COMBAT_TASKS:
                return issues
            models = [('flash_classifier', self.ctx.model_config.flash_classifier)]
            if app_id in {'lost_void', 'intel_board', 'hollow_eval_speed'}:
                models.append(('lost_void_det', self.ctx.model_config.lost_void_det))
            if app_id == 'withered_domain':
                models.append(('hollow_zero_event', self.ctx.model_config.hollow_zero_event))
            for folder, name in models:
                if not self.model_exists(folder, name):
                    issue('missing_model', f'缺少识别模型 {name}，请到资源下载中下载', 'resource_manager_interface', 'resource_management_interface')
            config = (self.ctx.battle_assistant_config if app_id in {'auto_battle', 'dodge_assistant'}
                      else self.ctx.run_context.get_config(app_id, instance_idx, group_id))
            if app_id in {'charge_plan', 'notorious_hunt'}:
                plans = config.plan_list
                if not plans:
                    issue('missing_plan', '尚未添加计划，请先选择副本、次数和战斗配置')
                for idx, plan in enumerate(plans, 1):
                    if not isinstance(plan.plan_times, int) or isinstance(plan.plan_times, bool) or plan.plan_times < 0:
                        issue('invalid_plan', f'计划 {idx} 的目标次数无效，请填写非负整数')
                    if plan.plan_times == 0:
                        continue
                    self._check_team_and_battle(plan.predefined_team_idx, plan.auto_battle_config, issues, app_id, f'计划 {idx}')
            elif app_id == 'shiyu_defense':
                # 新版通过 ChoosePredefinedTeam 扫描游戏内编队；旧 team_list 不再是准入条件。
                pass
            elif app_id in {'lost_void', 'withered_domain'}:
                folder = 'lost_void_challenge' if app_id == 'lost_void' else 'hollow_zero_challenge'
                profile = self._config_file(folder, config.challenge_config)
                if profile is None:
                    issue('missing_profile', f'挑战方案「{config.challenge_config or "未选择"}」不存在，请重新选择')
                else:
                    data = yaml.safe_load(profile.read_text(encoding='utf-8'))
                    if not isinstance(data, dict):
                        raise ValueError(f'挑战方案 {profile.name} 格式无效')
                    self._check_team_and_battle(data.get('predefined_team_idx', -1), data.get('auto_battle', '全配队通用'), issues, app_id, '挑战方案')
            else:
                battle = getattr(config, 'auto_battle_config', getattr(config, 'auto_battle', None))
                if app_id == 'dodge_assistant':
                    battle = config.dodge_assistant_config
                    if self._config_file('dodge', battle) is None:
                        issue('missing_battle', f'闪避脚本「{battle or "未选择"}」不存在，请重新选择')
                    return issues
                if battle is not None:
                    self._check_team_and_battle(getattr(config, 'predefined_team_idx', -1), battle, issues, app_id, '任务')
        except Exception as exc:
            issue('config_error', f'配置读取失败：{exc}。请检查当前账号的任务设置')
        return issues

    def _config_file(self, folder: str, name: str) -> Path | None:
        """只认可配置目录内的文件，保留正式、合并与示例配置的回退规则。"""
        if not isinstance(name, str) or not name or Path(name).name != name or name in {'.', '..'}:
            return None
        root = (self.config_root / folder).resolve()
        for suffix in ('.yml', '.merged.yml', '.sample.yml'):
            candidate = root / f'{name}{suffix}'
            if candidate.is_file() and candidate.resolve().parent == root:
                return candidate
        return None

    def _check_team_and_battle(
        self, team_idx: int, battle: str, issues: list[ApplicationIssue], app_id: str, label: str,
    ) -> None:
        # -1 是沿用当前队伍，不是“未配置”。选了预备队时使用该队自己的脚本。
        if not isinstance(team_idx, int) or isinstance(team_idx, bool) or team_idx < -1:
            issues.append(ApplicationIssue('missing_team', f'{label}的编队编号无效，请重新选择', app_id))
        elif team_idx >= 0:
            team = self.ctx.team_config.get_team_by_idx(team_idx)
            if team is None:
                issues.append(ApplicationIssue('missing_team', f'{label}选择的预备编队已不存在，请重新选择', app_id))
            else:
                battle = team.auto_battle
        if not battle or self._config_file('auto_battle', battle) is None:
            issues.append(ApplicationIssue('missing_battle', f'{label}的战斗脚本「{battle or "未选择"}」不存在，请重新选择', app_id))
