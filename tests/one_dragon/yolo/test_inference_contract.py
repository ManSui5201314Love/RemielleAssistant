"""公共视觉层的单帧格式、图像所有权与近期历史回归，不加载真实模型。"""
from __future__ import annotations

import numpy as np
import pytest

from one_dragon.yolo import onnx_utils
from one_dragon.yolo.detect_utils import DetectClass, DetectContext
from one_dragon.yolo.yolov8_onnx_cls import (
    ClassificationResult,
    RunContext,
    Yolov8Classifier,
)
from one_dragon.yolo.yolov8_onnx_det import Yolov8Detector


def detector() -> Yolov8Detector:
    model = Yolov8Detector.__new__(Yolov8Detector)
    model.idx_2_class = {0: DetectClass(0, '入口'), 1: DetectClass(1, '距离')}
    model.class_2_idx = {'入口': 0, '距离': 1}
    model.category_2_idx = {'导航': [0, 1]}
    return model


def detection_context() -> DetectContext:
    context = DetectContext(np.zeros((100, 200, 3), dtype=np.uint8), 100.0)
    context.scale_height, context.scale_width = 50, 100
    context.conf = 0.6
    return context


def test_one_candidate_keeps_its_axis_and_restores_coordinates():
    output = [np.array([[[50], [25], [20], [10], [.95], [.1]]], dtype=np.float32)]
    result = detector().process_output(output, detection_context())
    assert len(result) == 1 and result[0].detect_class.class_id == 0
    assert (result[0].x1, result[0].y1, result[0].x2, result[0].y2) == (80, 40, 120, 60)


def test_zero_candidates_are_a_valid_empty_detection():
    assert detector().process_output([np.empty((1, 6, 0), dtype=np.float32)], detection_context()) == []


def test_label_filter_does_not_change_onnx_output_or_later_filter():
    raw = np.array([[[50, 30], [25, 20], [20, 10], [10, 8], [.95, .1], [.1, .96]]], dtype=np.float32)
    before = raw.copy()
    context = detection_context()
    context.label_list = ['入口']
    first = detector().process_output([raw], context)
    np.testing.assert_array_equal(raw, before)
    context.label_list = ['距离']
    second = detector().process_output([raw], context)
    assert [item.detect_class.class_id for item in first] == [0]
    assert [item.detect_class.class_id for item in second] == [1]


def test_read_only_onnx_output_can_be_filtered():
    raw = np.array([[[50, 30], [25, 20], [20, 10], [10, 8], [.95, .1], [.1, .96]]], dtype=np.float32)
    raw.setflags(write=False)
    context = detection_context()
    context.label_list = ['距离']
    assert [item.detect_class.class_id for item in detector().process_output([raw], context)] == [1]


@pytest.mark.parametrize('output', [
    [], [np.zeros((2, 6, 3), dtype=np.float32)], [np.zeros((6, 3), dtype=np.float32)],
    [np.zeros((1, 4, 3), dtype=np.float32)], [np.full((1, 6, 2), np.nan, dtype=np.float32)],
    [np.full((1, 6, 2), np.inf, dtype=np.float32)],
])
def test_invalid_detector_output_is_an_explicit_error(output):
    with pytest.raises(ValueError, match='模型输出'):
        detector().process_output(output, detection_context())


def test_single_class_output_is_valid():
    model = Yolov8Classifier.__new__(Yolov8Classifier)
    context = RunContext(np.zeros((2, 2, 3), dtype=np.uint8), 100.0)
    assert model.process_output([np.array([[.95]], dtype=np.float32)], context).class_idx == 0
    assert model.process_output([np.array([[.4]], dtype=np.float32)], context).class_idx == -1


@pytest.mark.parametrize('output', [
    [], [np.empty((1, 0), dtype=np.float32)], [np.zeros((2, 3), dtype=np.float32)],
    [np.zeros((3,), dtype=np.float32)], [np.array([[np.nan, .99]], dtype=np.float32)],
    [np.array([[.1, np.inf]], dtype=np.float32)],
])
def test_invalid_classifier_output_is_an_explicit_error(output):
    context = RunContext(np.zeros((2, 2, 3), dtype=np.uint8), 100.0)
    with pytest.raises(ValueError, match='模型输出'):
        Yolov8Classifier.__new__(Yolov8Classifier).process_output(output, context)


def test_classification_history_keeps_recent_and_expires_old_frames():
    image = np.zeros((2, 2, 3), dtype=np.uint8)
    model = Yolov8Classifier.__new__(Yolov8Classifier)
    model.keep_result_seconds = 2
    model.run_result_history = []
    for timestamp in [96.0, 98.0, 99.0, 100.0]:
        model.record_result(RunContext(image, timestamp), ClassificationResult(image, 1, timestamp))
    assert [item.run_time for item in model.run_result_history] == [98.0, 99.0, 100.0]
    assert model.last_run_result.run_time == 100.0


@pytest.mark.parametrize('kind', ['classifier', 'detector'])
def test_recent_history_has_a_pixel_memory_budget(kind):
    model = (Yolov8Classifier if kind == 'classifier' else Yolov8Detector).__new__(
        Yolov8Classifier if kind == 'classifier' else Yolov8Detector)
    model.keep_result_seconds = 2
    model.run_result_history = []
    for index in range(60):
        image = np.zeros((360, 640, 3), dtype=np.uint8)
        timestamp = 100.0 + index * .01
        if kind == 'classifier':
            model.record_result(RunContext(image, timestamp), ClassificationResult(image, 1, timestamp))
        else:
            model.record_result(DetectContext(image, timestamp), [])
    assert sum(item.raw_image.nbytes for item in model.run_result_history) <= 32 * 1024 * 1024
    assert model.last_run_result.run_time == pytest.approx(100.59)


@pytest.mark.parametrize('shape,target', [((10, 20, 3), (40, 40)), ((20, 10, 3), (40, 40)),
                                       ((12, 22, 3), (22, 12)), ((1, 1, 3), (1, 1))])
def test_preprocessing_preserves_rgb_padding_and_owns_contiguous_float32(shape, target):
    image = np.arange(np.prod(shape), dtype=np.uint8).reshape(shape)
    before = image.copy()
    image.setflags(write=False)
    width, height = target
    tensor, scaled_height, scaled_width = onnx_utils.scale_input_image_u(image, width, height)
    assert tensor.shape == (1, 3, height, width) and tensor.dtype == np.float32
    assert tensor.flags.c_contiguous
    assert not np.shares_memory(image, tensor)
    np.testing.assert_array_equal(image, before)
    if scaled_height < height:
        np.testing.assert_allclose(tensor[0, :, scaled_height:, :], 114 / 255, atol=1e-7)
    if scaled_width < width:
        np.testing.assert_allclose(tensor[0, :, :, scaled_width:], 114 / 255, atol=1e-7)
    if (width, height) == (shape[1], shape[0]):
        np.testing.assert_allclose(tensor[0], image.transpose(2, 0, 1) / 255, atol=1e-7)


@pytest.mark.parametrize('image,width,height', [
    (np.zeros((0, 10, 3), dtype=np.uint8), 8, 8),
    (np.zeros((10, 0, 3), dtype=np.uint8), 8, 8),
    (np.zeros((10, 10), dtype=np.uint8), 8, 8),
    (np.zeros((10, 10, 4), dtype=np.uint8), 8, 8),
    (np.zeros((10, 10, 3), dtype=np.uint8), 0, 8),
])
def test_invalid_preprocessing_input_is_rejected_clearly(image, width, height):
    with pytest.raises(ValueError, match='图片|尺寸'):
        onnx_utils.scale_input_image_u(image, width, height)


@pytest.mark.parametrize('dtype', [np.uint8, np.float32])
def test_strided_read_only_rgb_input_is_not_modified(dtype):
    source = np.broadcast_to(np.array([255, 64, 0], dtype=dtype), (8, 32, 3))
    image = source[:, ::2]
    before = image.copy()
    tensor, height, width = onnx_utils.scale_input_image_u(image, 16, 16)
    assert (height, width) == (8, 16) and tensor.flags.c_contiguous
    assert not np.shares_memory(tensor, image)
    np.testing.assert_array_equal(image, before)
    expected = np.broadcast_to(np.array([1., 64 / 255, 0.])[:, None, None], (3, 8, 16))
    np.testing.assert_allclose(tensor[0, :, :8], expected, atol=1e-7)
