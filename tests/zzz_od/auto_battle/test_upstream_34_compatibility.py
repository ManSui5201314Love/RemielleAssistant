"""离线检查 3.4 角色资产、战斗配置和头像变体兼容性。"""

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
import yaml

from one_dragon.base.geometry.point import Point
from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.matcher.match_result import MatchResult
from one_dragon.base.screen.template_loader import TemplateLoader
from one_dragon.utils import os_utils
from zzz_od.application.battle_assistant.auto_battle_config import (
    get_auto_battle_op_config_list,
)
from zzz_od.application.random_play.random_play_app import RandomPlayApp
from zzz_od.auto_battle.auto_battle_context import AutoBattleContext
from zzz_od.auto_battle.auto_battle_operator import AutoBattleOperator
from zzz_od.auto_battle.auto_battle_state_record_service import (
    AutoBattleStateRecordService,
)
from zzz_od.game_data.agent import AgentEnum


@pytest.mark.parametrize('agent', [AgentEnum.SUNBRINGER.value, AgentEnum.ROBIN.value, AgentEnum.KAFKA.value])
def test_new_agent_avatar_variants_are_readable(agent) -> None:
    loader = TemplateLoader()
    for variant in agent.template_id_list:
        for prefix in ('avatar_1_', 'avatar_2_', 'avatar_chain_', 'avatar_quick_'):
            template = loader.get_template('battle', prefix + variant)
            assert template is not None
            assert template.raw is not None
            assert template.raw.size > 0


def test_cached_avatar_is_first_without_discarding_other_variants() -> None:
    agent = AgentEnum.ROBIN.value
    original = agent.template_id_list.copy()
    assert agent.get_template_id_priority_list(original[-1]) == [original[-1], *original[:-1]]
    assert agent.get_template_id_priority_list('已下架皮肤') == ['已下架皮肤', *original]
    assert agent.template_id_list == original


@pytest.mark.parametrize('method, prefix', [
    ('_match_chain_agent_in', 'avatar_chain_'),
    ('_match_quick_assist_agent_in', 'avatar_quick_'),
])
def test_avatar_matching_recovers_from_missing_cached_skin(method: str, prefix: str) -> None:
    ctx = MagicMock()
    ctx.debug_trace_bus = None
    agent = AgentEnum.ROBIN.value
    cached = '已下架皮肤'
    ctx.template_loader.get_template.side_effect = lambda group, name: None if name.endswith(cached) else object()
    ctx.tm.match_template.side_effect = lambda image, group, name, threshold: MagicMock(max=object() if name.endswith(agent.template_id_list[-1]) else None)
    battle = AutoBattleContext(ctx)
    result = getattr(battle, method)(np.zeros((10, 10, 3), dtype=np.uint8), [(agent, cached)], Rect(0, 0, 10, 10))
    assert result is agent
    assert [call.args[2] for call in ctx.tm.match_template.call_args_list] == [prefix + name for name in agent.template_id_list]
    assert not ctx.controller.mock_calls


def test_video_store_avatar_matching_tries_second_skin_after_first_miss() -> None:
    ctx = MagicMock()
    ctx.screen_loader.get_area.return_value = MagicMock(rect=Rect(0, 0, 10, 10), left_top=Point(20, 30))
    match = MatchResult(1, 1, 2, 3, 4)
    ctx.tm.match_one_by_feature.side_effect = [None, match]
    host = object.__new__(RandomPlayApp)
    host.ctx = ctx
    assert host.get_pos_by_avatar(np.zeros((10, 10, 3), dtype=np.uint8), AgentEnum.ROBIN.value.agent_name) is match
    assert ctx.tm.match_one_by_feature.call_count == 2
    assert (match.x, match.y) == (21, 32)
    assert not ctx.controller.mock_calls


def state_updates(data: object) -> Iterator[str]:
    """遍历状态写入参数，表达式字段 states 不属于状态名称。"""
    if isinstance(data, dict):
        if isinstance(data.get('state'), str):
            yield data['state']
        for child in data.values():
            yield from state_updates(child)
    elif isinstance(data, list):
        for child in data:
            yield from state_updates(child)


def test_builtin_custom_state_updates_use_valid_names() -> None:
    root = Path(os_utils.get_work_dir()) / 'config'
    service = AutoBattleStateRecordService()
    invalid = []
    for directory in ('auto_battle', 'auto_battle_operation', 'auto_battle_state_handler'):
        for file in (root / directory).glob('*.yml'):
            for state in state_updates(yaml.safe_load(file.read_text(encoding='utf-8'))):
                if not service.is_valid_state(state):
                    invalid.append(f'{file.name}: {state}')
    assert not invalid, '\n'.join(invalid)


def test_builtin_battle_configs_build_without_devices() -> None:
    ctx = MagicMock()
    battle = AutoBattleContext(ctx)
    for config in get_auto_battle_op_config_list('auto_battle'):
        operator = AutoBattleOperator(battle, 'auto_battle', config.value)
        try:
            operator.init()
            assert operator._inited
        finally:
            operator.dispose()
    assert not ctx.controller.mock_calls
