"""验证窗口恢复和失败取证，不连接游戏或初始化输入设备。"""

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from one_dragon.base.operation.operation import Operation
from one_dragon.base.operation.operation_node import operation_node
from one_dragon.base.operation.operation_round_result import OperationRoundResult
from one_dragon.utils import cv2_utils, debug_utils


class CaptureOperation(Operation):
    """用实际节点循环验证截图失败时是否仍执行了节点。"""

    @operation_node(name='测试截图', is_start_node=True, node_max_retry_times=2)
    def capture(self) -> OperationRoundResult:
        self.ctx.node_called()
        return self.round_success('已完成')


def context() -> MagicMock:
    """创建无设备的运行上下文。"""
    ctx = MagicMock()
    ctx.debug_trace_bus = None
    ctx.run_context.is_context_stop = False
    ctx.run_context.is_context_pause = False
    ctx.notify_config.enable_notify = False
    return ctx


def test_debug_image_survives_chinese_install_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    directory = tmp_path / '蕾米埃尔安装验证' / '.debug' / 'images'
    directory.mkdir(parents=True)
    monkeypatch.setattr(debug_utils, 'get_debug_image_dir_path', lambda: str(directory))
    image = np.full((8, 12, 3), (25, 80, 190), dtype=np.uint8)
    name = debug_utils.save_debug_image(image, file_name='失败画面')
    result = cv2_utils.read_image(str(directory / f'{name}.png'))
    assert result is not None
    np.testing.assert_array_equal(result, image)


def test_debug_image_write_failure_is_reported(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(debug_utils, 'get_debug_image_dir_path', lambda: str(tmp_path / 'missing'))
    with pytest.raises(OSError):
        debug_utils.save_debug_image(np.zeros((8, 8, 3), dtype=np.uint8))


def test_window_loss_retries_with_interval_and_recovers(monkeypatch: pytest.MonkeyPatch) -> None:
    from one_dragon.base.controller.controller_base import GameWindowNotReadyError

    ctx = context()
    screen = np.zeros((8, 8, 3), dtype=np.uint8)
    ctx.controller.screenshot.side_effect = [GameWindowNotReadyError(), (1.0, screen)]
    waits = []
    monkeypatch.setattr(Operation, '_after_round_wait', lambda self, **kwargs: waits.append(kwargs))
    op = CaptureOperation(ctx, need_check_game_win=False, node_max_retry_times=2)
    assert op.execute().success
    ctx.node_called.assert_called_once()
    assert any(item.get('wait') == 1 for item in waits)
    assert ctx.controller.screenshot.call_count == 2


def test_window_loss_is_bounded_and_never_runs_node(monkeypatch: pytest.MonkeyPatch) -> None:
    from one_dragon.base.controller.controller_base import GameWindowNotReadyError

    ctx = context()
    ctx.controller.screenshot.side_effect = GameWindowNotReadyError()
    monkeypatch.setattr(Operation, '_after_round_wait', lambda self, **kwargs: None)
    op = CaptureOperation(ctx, need_check_game_win=False, node_max_retry_times=2)
    op.last_screenshot = np.zeros((8, 8, 3), dtype=np.uint8)
    result = op.execute()
    assert not result.success
    assert result.status == '游戏窗口未就绪'
    assert ctx.controller.screenshot.call_count == 3
    ctx.node_called.assert_not_called()
    assert op.last_screenshot is None


@pytest.mark.parametrize('disk_failure', [False, True])
def test_normal_failure_preserves_result_and_attempts_capture(monkeypatch: pytest.MonkeyPatch, disk_failure: bool) -> None:
    ctx = context()
    ctx.controller.screenshot.return_value = (1.0, np.zeros((8, 8, 3), dtype=np.uint8))
    monkeypatch.setattr(CaptureOperation, 'capture', operation_node(name='测试截图', is_start_node=True)(
        lambda self: self.round_fail('未识别画面')
    ))
    save = MagicMock(side_effect=OSError('磁盘不可写') if disk_failure else None, return_value='失败截图')
    monkeypatch.setattr(Operation, 'save_screenshot', save)
    result = CaptureOperation(ctx, need_check_game_win=False).execute()
    assert not result.success
    assert result.status == '未识别画面'
    save.assert_called_once()
