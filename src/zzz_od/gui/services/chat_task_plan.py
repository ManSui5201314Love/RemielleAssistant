"""将模型提议限制为当前账号可选任务。只有本机编辑器能提交最终版本。"""
from __future__ import annotations

from copy import copy, deepcopy
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from one_dragon.base.config.yaml_operator import YamlOperator
from one_dragon.base.operation.application.application_const import (
    DEFAULT_GROUP_ID,
    ONE_DRAGON_APP_ID,
)
from one_dragon.base.operation.application.application_selection import (
    ApplicationSelection,
    selection_scope,
)
from one_dragon.base.operation.application_run_record import AppRunRecord
from zzz_od.ai.game_tools import GameTools, ToolRequest
from zzz_od.ai.task_plan import (
    SIGN_IN,
    daily_choice,
    daily_scope,
    remembered_mission,
    sign_in_choice,
)
from zzz_od.application.charge_plan.charge_plan_config import (
    ChargePlanConfig,
    ChargePlanItem,
)
from zzz_od.application.charge_plan.one_time_charge import OneTimeCharge

if TYPE_CHECKING:
    from one_dragon.base.operation.application.application_config import (
        ApplicationConfig,
    )
    from zzz_od.ai.memory import MemoryStore


@dataclass(slots=True)
class PlanDraft:
    order: tuple[str, ...]
    enabled: frozenset[str]
    generation: int
    source: str
    mission: str = ''
    times: int = 1
    until_empty: bool = False
    sign: str = ''
    warning: str = ''
    revision: int = 0
    view: dict[str, Any] = field(default_factory=dict)
    selection: ApplicationSelection | None = None


class PlanInputError(ValueError):
    """模型可在生成首张清单之前纠正的参数错误，不包含账号、配置或调度失败。"""


class ChatTaskPlanner:
    def __init__(self, tools: GameTools, memory: MemoryStore) -> None:
        self.tools = tools
        self.ctx = tools.ctx
        self.memory = memory

    def _names(self, account: int) -> dict[str, str]:
        self.tools.account_name(account)
        if not self.ctx.ready_for_application:
            raise ValueError('应用还在初始化，请稍后再试')
        group = self.ctx.app_group_manager.get_one_dragon_group_config(account)
        run = self.ctx.run_context
        return {row.app_id: self.tools.task_name(row.app_id) for row in group.app_list
                if row.app_id != ONE_DRAGON_APP_ID and not row.app_id.startswith('group_')
                and run.is_app_registered(row.app_id) and run.is_app_standalone_available(row.app_id)}

    def _missions(self) -> dict[str, str]:
        book = self.ctx.compendium_service
        result: dict[str, str] = {}
        for category in book.get_charge_plan_category_list():
            if category.value not in {'实战模拟室', '区域巡防', '专业挑战室', '恶名狩猎'}:
                continue
            for kind in book.get_charge_plan_mission_type_list(category.value):
                if kind.value in {'自定义模板', '代理人方案培养'}:
                    continue
                missions = book.get_charge_plan_mission_list(category.value, kind.value)
                for mission in missions or [None]:
                    key = '|'.join((category.value, kind.value, mission.value if mission else ''))
                    result[key] = ' · '.join(str(row.label) for row in (category, kind, mission) if row)
        return result

    def _daily(self, account: int, names: dict[str, str]) -> tuple[list[str], str, str]:
        try:
            entries = self.memory.retrieve(account, '日常安排', limit=200)
        except (ValueError, OSError):
            return daily_choice(names, [])[0], '记忆暂不可用，已列精简日常', ''
        return daily_choice(names, entries)

    def options(self, account: int, arguments: dict[str, Any]) -> dict[str, Any]:
        self.tools.validate('get_task_options', arguments)
        names = self._names(account)
        keys, source, _ = self._daily(account, names)
        query = arguments.get('query', '').strip().casefold()
        missions = self._missions() if 'charge_plan' in names else {}
        return {'ok': True, 'daily_ids': keys, 'source': source,
                'tasks': [{'id': key, 'name': name} for key, name in names.items()],
                'missions': [{'id': key, 'label': label} for key, label in missions.items()
                             if query and query in (label + key).casefold()]}

    def prepare(self, account: int, text: str, arguments: dict[str, Any]) -> ToolRequest:
        try:
            self.tools.validate('draft_task_plan', arguments)
        except ValueError as error:
            raise PlanInputError(str(error)) from error
        names = self._names(account)
        if set(arguments.get('app_ids', [])) - names.keys():
            raise PlanInputError('清单中有当前账号不可用的任务，请先查询 get_task_options')
        if 'times' in arguments and arguments.get('until_empty'):
            raise PlanInputError('请选择固定次数或用到电量不足')
        preference = ''
        use_daily, excluded = daily_scope(text, names)
        if 'app_ids' not in arguments or use_daily:
            keys, source, preference = self._daily(account, names)
        else:
            keys, source = arguments['app_ids'], '按这次的要求'
        keys = [key for key in keys if key not in excluded]
        if not keys:
            raise ValueError('没有匹配的日常任务，请说明本次要做哪些事')
        mission, times, until_empty = '', 1, False
        if 'charge_plan' in keys:
            missions = self._missions()
            if use_daily:
                # 临时跳过别的任务也不允许模型扩大体力范围。
                mission, times = remembered_mission(preference, missions)
            else:
                mission = arguments.get('mission_id', '')
                if mission and mission not in missions:
                    raise PlanInputError('未找到指定的副本，请重新查询材料名称')
                times, until_empty = arguments.get('times', 1), arguments.get('until_empty', False)
        elif 'charge_plan' not in excluded and arguments.keys() & {'mission_id', 'times', 'until_empty'}:
            raise PlanInputError('请先把体力刷本加入清单')
        draft = PlanDraft(tuple(keys), frozenset(keys), self.ctx.run_context.stop_generation, source,
                          mission, times, until_empty)
        if 'daily_signin' in keys:
            draft.sign = sign_in_choice(text) or sign_in_choice(preference)
        self._refresh(account, draft)
        return ToolRequest('draft_task_plan', {}, account, '本次任务', self._details(draft), guard=draft)

    @staticmethod
    def _temporary(config: ApplicationConfig, **overrides: str | bool) -> ApplicationConfig:
        """仅供签到和咖啡这类纯键值配置使用，去掉写入路径并隔离嵌套值。"""
        temporary = copy(config)
        YamlOperator.__init__(temporary, file_path=None)
        temporary.data = {**deepcopy(config.data), **overrides}
        return temporary

    def _charge(self, account: int, draft: PlanDraft) -> OneTimeCharge:
        category, kind, mission = draft.mission.split('|')
        saved = self.ctx.run_context.get_config('charge_plan', account, DEFAULT_GROUP_ID)
        item = next((plan for plan in saved.plan_list if (plan.category_name, plan.mission_type_name,
                     plan.mission_name) == (category, kind, mission or None)), None)
        if item is None:
            item = ChargePlanItem(category_name=category, mission_type_name=kind, mission_name=mission or None)
        if ChargePlanConfig.validate_item(self.ctx, item):
            raise ValueError('副本目录发生变化，请重新选择')
        return OneTimeCharge(item, draft.times, draft.until_empty)

    def _refresh(self, account: int, draft: PlanDraft) -> None:
        names = self._names(account)
        if set(draft.order) - names.keys():
            raise ValueError('有任务已不可用，请重新安排')
        run = self.ctx.run_context
        if run.stop_generation != draft.generation:
            raise ValueError('任务已停止，原清单失效，请重新安排')
        keys = tuple(key for key in draft.order if key in draft.enabled)
        missions = self._missions() if 'charge_plan' in keys else {}
        charge = None
        if 'charge_plan' in keys and draft.mission:
            if draft.mission not in missions:
                raise ValueError('该副本已不可用，请重新选择')
            charge = self._charge(account, draft)
        configs: list[tuple[str, ApplicationConfig]] = []
        if charge:
            configs.append(('charge_plan', charge))
        if 'daily_signin' in keys:
            signin = run.get_config('daily_signin', account, DEFAULT_GROUP_ID)
            selected = draft.sign or signin.selected_sign
            if selected in SIGN_IN:
                names['daily_signin'] += ' · ' + SIGN_IN[selected]
                if draft.sign:
                    configs.append(('daily_signin', self._temporary(signin, selected_sign=selected)))
        if 'coffee' in keys:
            coffee = run.get_config('coffee', account, DEFAULT_GROUP_ID)
            if getattr(coffee, 'run_charge_plan_afterwards', False):
                # 咖啡的普通任务可以连跑体力。清单只允许按本人确认的顺序单独刷本。
                configs.append(('coffee', self._temporary(coffee, run_charge_plan_afterwards=False)))
        # 预检和正式启动读取同一个临时配置，未勾选的行不会进入运行清单。
        selection = ApplicationSelection(account, keys or draft.order, tuple(configs))
        rows = []
        ready = 0
        blocked = False
        common = ''
        with selection_scope(self.ctx, selection):
            for key in draft.order:
                reason, state = '', 'off'
                if key in draft.enabled:
                    record = run.get_run_record(key, account)
                    if key == 'charge_plan' and not charge:
                        state, reason = 'blocked', '请选择本次要刷的副本'
                    elif key != 'charge_plan' and record and record.run_status_under_now == AppRunRecord.STATUS_SUCCESS:
                        state, reason = 'done', '本周期已完成，将跳过'
                    else:
                        issues = run.get_application_issues(key, account, DEFAULT_GROUP_ID)
                        if issues:
                            state = 'skip' if all(i.can_skip_task for i in issues) else 'blocked'
                            issue = next((i for i in issues if not i.can_skip_task), issues[0])
                            if issue.code == 'game_path':
                                common = '请先在账号设置中选择游戏路径'
                            else:
                                reason = ('将跳过 · ' if state == 'skip' else '') + self.tools.issue_text(issue)
                        else:
                            state = 'ready'
                            ready += 1
                    blocked |= state == 'blocked'
                rows.append({'id': key, 'name': names[key], 'checked': key in draft.enabled, 'state': state, 'reason': reason})
        if not ready and not blocked:
            common = ('请至少选择一项任务' if not keys else '勾选的任务都已完成或缺少配置')
        skipped = tuple((row['id'], '本周期已完成' if row['state'] == 'done' else row['reason'].removeprefix('将跳过 · '))
                        for row in rows if row['state'] in {'done', 'skip'})
        draft.selection = replace(selection, skipped=skipped) if ready and not blocked else None
        item = charge.plan_list[0] if charge else None
        team = '当前队伍' if not item or item.predefined_team_idx < 0 else f'预备队 {item.predefined_team_idx + 1}'
        draft.view = {
            'revision': draft.revision, 'source': draft.source, 'rows': rows, 'ready': ready,
            'account_name': self.tools.account_name(account), 'can_start': draft.selection is not None, 'warning': common,
            'choices': [{'id': key, 'name': name} for key, name in names.items() if key not in draft.order],
            'missions': [{'id': key, 'label': label} for key, label in missions.items()],
            'mission_id': draft.mission, 'mission_label': missions.get(draft.mission, ''),
            'times': draft.times, 'until_empty': draft.until_empty,
            'combat': f'{team} · {item.auto_battle_config} · {item.level} · {item.card_num}' if item else '',
        }

    @staticmethod
    def _details(draft: PlanDraft) -> str:
        names = [row['name'] for row in draft.view['rows'] if row['checked']]
        if draft.view['mission_label']:
            count = '用到电量不足' if draft.until_empty else f'{draft.times} 次'
            names.append(f"{draft.view['mission_label']} · {count}")
        return '、'.join(names) or '请至少选择一项任务'

    @staticmethod
    def preview(request: ToolRequest) -> dict[str, Any]:
        view = deepcopy(request.guard.view)
        skip = any(row['state'] == 'skip' for row in view['rows'])
        label = '跳过缺项并开始' if skip else f"开始 {view['ready']} 项" if view['ready'] else '开始'
        return {'plan': view, 'confirm_text': label, 'warning': request.guard.warning}

    def edit(self, request: ToolRequest, revision: int, action: str, value: object) -> bool:
        old: PlanDraft = request.guard
        if type(revision) is not int or revision != old.revision:
            return False
        new = replace(old, revision=revision + 1, warning='')
        if action == 'add' and isinstance(value, str) and value in {r['id'] for r in old.view['choices']}:
            new.order += (value,)
            new.enabled |= {value}
        elif action in ('toggle', 'up', 'down') and isinstance(value, str) and value in old.order:
            if action == 'toggle':
                new.enabled ^= {value}
            else:
                order = list(old.order)
                pos = order.index(value)
                target = pos + (1 if action == 'down' else -1)
                if not 0 <= target < len(order):
                    return False
                order[pos], order[target] = order[target], order[pos]
                new.order = tuple(order)
        elif 'charge_plan' not in old.enabled:
            return False
        elif action == 'mission' and isinstance(value, str) and value in {r['id'] for r in old.view['missions']}:
            new.mission = value
        elif action == 'times' and type(value) is int and 1 <= value <= 99 and not old.until_empty:
            new.times = value
        elif action == 'until_empty' and type(value) is bool:
            new.until_empty = value
        else:
            return False
        self._refresh(request.account, new)
        request.guard, request.details = new, self._details(new)
        return True

    def recheck(self, request: ToolRequest) -> str:
        draft: PlanDraft = request.guard
        previous = draft.view
        self._refresh(request.account, draft)
        request.details = self._details(draft)
        if draft.view != previous:
            draft.revision += 1
            draft.view['revision'] = draft.revision
            return '运行条件有变化，请核对后再开始'
        if draft.selection is None:
            return '请勾选可运行的任务，并补齐必要设置'
        service = getattr(self.tools.schedules, 'service', None)
        if (self.ctx.run_context.is_busy or self.tools.pending_run(request.account)
                or getattr(service, 'pending_count', 0)):
            return '已有任务在运行，等它结束后再点开始'
        return ''

    def execute(self, request: ToolRequest) -> dict[str, Any]:
        draft: PlanDraft = request.guard
        if draft.selection is None:
            raise ValueError('没有可运行的任务')
        future = self.tools.schedules.submit_plan(draft.selection, draft.generation)
        result = self.tools.track_run(request.account, future)
        result['selected_tasks'] = request.details
        result['will_skip'] = [row['name'] for row in draft.view['rows'] if row['state'] in {'done', 'skip'}]
        if draft.view['mission_label']:
            request.title += ' · ' + request.details.rsplit('、', 1)[-1]
        return result
