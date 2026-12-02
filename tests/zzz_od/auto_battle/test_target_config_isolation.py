from copy import deepcopy
from types import SimpleNamespace

from zzz_od.auto_battle.auto_battle_target_context import AutoBattleTargetContext
from zzz_od.game_data.target_state import DETECTION_TASKS


def test_battle_config_intervals_do_not_modify_shared_task_definitions():
    original = deepcopy(DETECTION_TASKS)
    first = AutoBattleTargetContext(SimpleNamespace())
    second = AutoBattleTargetContext(SimpleNamespace())

    first._apply_config_intervals(0.3, 0.5)

    assert original == DETECTION_TASKS
    assert next(task for task in second.tasks if task.task_id == 'lock_on').interval == 0
    first._apply_config_intervals(0, 0)
    assert next(task for task in first.tasks if task.task_id == 'lock_on').interval == 0
    assert first._current_intervals['lock_on'] == 0
