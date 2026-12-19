"""用旧计算顺序和实际代理人配色核对原生与兼容后端。"""
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import pytest

from one_dragon.utils import cv2_utils
from one_dragon.yolo.detect_utils import compute_iou, multiclass_nms, nms
from remielle_core import vision
from zzz_od.game_data.agent import AgentEnum, AgentStateCheckWay


def reference_nms(boxes, scores, threshold):
    order = np.argsort(scores)[::-1]
    keep = []
    with np.errstate(invalid='ignore', divide='ignore'):
        while order.size:
            keep.append(order[0])
            remaining = order[1:]
            iou = compute_iou(boxes[order[0]], boxes[remaining])
            order = remaining[iou < threshold]
    return keep


def candidates(seed, count):
    rng = np.random.default_rng(seed)
    boxes = rng.integers(0, 80, (count, 4)).astype(np.float32)
    boxes[:, 2:] += boxes[:, :2] + 1
    return boxes, rng.integers(0, 6, count).astype(np.float32)


@pytest.mark.parametrize('threshold', [0., 0.1, 0.5, 1.])
def test_suppression_keeps_order_ties_and_class_boundaries(threshold):
    for n in (0, 1, 2, 12, 80, 250):
        boxes, scores = candidates(111, n)
        for dtype in (np.float32, np.float64):
            data = boxes[::-1].astype(dtype, copy=False)
            assert nms(data, scores, threshold) == reference_nms(data, scores, threshold)
        classes = np.arange(n) % 3
        expected = []
        for c in np.unique(classes):
            indices = np.where(classes == c)[0]
            expected.extend(indices[reference_nms(boxes[indices], scores[indices], threshold)])
        assert multiclass_nms(boxes, scores, classes, threshold) == expected
    exact = np.array([[0, 0, 8, 8], [0, 0, 4, 8], [0, 0, 8, 8]], np.float32)
    assert nms(exact, np.array([2, 1, 0]), 0.5) == [0]


def test_color_span_matches_all_agent_definitions():
    image = np.random.default_rng(71).integers(0, 256, (5, 187, 3), np.uint8)
    for agent in AgentEnum:
        for state in agent.value.state_list or []:
            if state.check_way != AgentStateCheckWay.FOREGROUND_COLOR_RANGE_LENGTH:
                continue
            for crop in (image[:1], image[:, 2:-2], image[:, ::-1]):
                mask = cv2_utils.filter_by_color(
                    crop, mode='hsv' if state.hsv_color else 'rgb',
                    hsv_color=state.hsv_color, hsv_diff=state.hsv_color_diff,
                    lower_rgb=state.lower_color, upper_rgb=state.upper_color,
                )
                expected = cv2.boundingRect(mask)[2] * state.max_length // crop.shape[1]
                actual = vision.color_span(crop, state.max_length, state.hsv_color, state.hsv_color_diff,
                                           state.lower_color, state.upper_color)
                assert actual == expected, state.template_id


def test_color_span_hue_wrap_empty_and_sparse_edges():
    hsv = np.uint8([[[90, 255, 220], [178, 255, 221], [60, 255, 255], [2, 200, 200], [4, 199, 220]]])
    rgb = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    assert vision.color_span(rgb, 100, (0, 255, 255), (4, 65, 65)) == 80
    assert vision.color_span(rgb[:, :0], 100, (0, 255, 255), (4, 65, 65)) == 0
    assert vision.color_span(rgb, 100, (179, 255, 255), (4, 65, 65)) == 60
    assert vision.color_span(np.zeros_like(rgb), 100, (40, 100, 200), (10, 20, 20)) == 0


def test_native_buffers_and_parallel_calls():
    if vision.native is None:
        assert vision.backend() == 'python'
        return
    assert vision.native.API_VERSION == 2
    for bad in (np.ones((3, 4), np.uint8), np.ones((1, 5), np.float32),
                np.ones((5, 4), np.float32)[::-1], np.ones((16385, 4), np.float32)):
        with pytest.raises((ValueError, TypeError)):
            vision.native.nms_sorted(bad, 0.3)
    with pytest.raises(ValueError):
        vision.native.color_span(np.zeros((1, 1, 3), np.uint8), (0, -1, 0), (255, 255, 255), 1)
    boxes, scores = candidates(0, 199)
    expected = reference_nms(boxes, scores, 0.3)
    with ThreadPoolExecutor(max_workers=3) as pool:
        assert all(row == expected for row in pool.map(lambda _: nms(boxes, scores, 0.3), range(20)))
