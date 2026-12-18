"""Remielle Core 与兼容后端必须逐项一致，扩展构建后的 CI 再走一次。"""
from __future__ import annotations

import os

import cv2
import numpy as np
import pytest

from remielle_core import vision


def reference(gray, low, high, maximum, split, background):
    values = gray.mean(axis=0)
    if split is not None:
        values = values[(values < split[0]) | (values > split[1])]
    if not len(values):
        return 0
    mask = (values >= low) & (values <= high)
    inverted = background and mask[0]
    if background and not mask[0]:
        mask = ~mask
    hits = np.flatnonzero(mask)
    length = hits[-1] - hits[0] + 1 if len(hits) else 0
    return int((len(values) - length if inverted else length) * maximum / len(values))


def test_forced_backend_and_self_check():
    if os.getenv('REMIELLE_CORE') == 'python':
        assert vision.backend() == 'python'
    if os.getenv('REMIELLE_CORE') == 'native':
        assert vision.backend() == 'native'
    assert vision.self_check()['backend'] == vision.backend()


@pytest.mark.parametrize('background,split', [(True, None), (False, (0, 30)), (False, None)])
def test_gray_span_and_separator_boundaries(background, split):
    rng = np.random.default_rng(148)
    for height, width in [(1, 1), (1, 185), (3, 99), (8, 240)]:
        for value in [0, 30, 31, 89, 90, 200, 201, 255, *([None] * 60)]:
            gray = (rng.integers(0, 256, (height, width), dtype=np.uint8) if value is None
                    else np.full((height, width), value, np.uint8))
            rgb = cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
            maximum = 100 if background else 120
            expected = reference(gray, 90, 200, maximum, split, background)
            assert vision.measure_bar(rgb, 90, 200, maximum, split, background) == expected
            assert vision.python_bar(gray, 90, 200, maximum, split, background) == expected


def test_empty_crop_and_all_separator_return_zero():
    assert vision.measure_bar(np.empty((0, 100, 3), np.uint8), 0, 90, 120) == 0
    assert vision.measure_bar(np.zeros((1, 185, 3), np.uint8), 90, 255, 120, [0, 30]) == 0


@pytest.mark.parametrize('height,width,target', [(1, 1, 1), (4, 256, 256), (41, 33, 64), (63, 80, 80)])
def test_pack_exact_float32_padding_strides_and_lifetime(height, width, target):
    rgb = np.arange(height * width * 3, dtype=np.uint8).reshape(height, width, 3)
    for frame in (rgb, rgb[:, ::-1], np.broadcast_to(rgb[0], rgb.shape)):
        ref = np.full((target, target, 3), 114, np.uint8)
        ref[:height, :width] = frame
        expected = ref.transpose(2, 0, 1)[None].astype(np.float32) / np.float32(255)
        frame.setflags(write=False)
        result = vision.pack_rgb(frame, target, target)
        np.testing.assert_array_equal(result, expected)
        assert result.flags.c_contiguous and not np.shares_memory(result, frame)
        vision.pack_rgb(np.zeros_like(rgb), target, target)
        np.testing.assert_array_equal(result, expected)


def test_reject_unsafe_frame_dimensions_before_allocation():
    frame = np.zeros((4, 8, 3), np.uint8)
    for width, height in ((7, 4), (8, 3), (0, 0), (-10, 4), (2**30, 2**30)):
        with pytest.raises(ValueError):
            vision.pack_rgb(frame, width, height)
    if vision.backend() == 'native':
        module = vision.native
        for image in (frame.astype(np.float32), frame[:, ::-1], frame[:, :, :2], frame[0]):
            with pytest.raises((ValueError, TypeError)):
                module.pack_rgb(image, 8, 4)
        with pytest.raises(ValueError):
            module.pack_rgb(frame, 7, 4)
        with pytest.raises(ValueError):
            module.measure_gray(frame, 0, 255, 120, -1, -1, False)


def test_missing_or_old_extension_falls_back_without_install_or_download(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv('REMIELLE_CORE', 'auto')
    monkeypatch.setattr(vision, 'import_module', lambda _: SimpleNamespace(API_VERSION=0))
    assert vision._load() is None

    def unavailable(name):
        raise ModuleNotFoundError(name, name=name)

    monkeypatch.setattr(vision, 'import_module', unavailable)
    assert vision._load() is None
    monkeypatch.setenv('REMIELLE_CORE', 'native')
    with pytest.raises(ModuleNotFoundError):
        vision._load()


def test_extreme_aspect_ratio_is_rejected_before_opencv():
    from one_dragon.yolo.onnx_utils import scale_input_image_u

    with pytest.raises(ValueError, match='尺寸'):
        scale_input_image_u(np.zeros((1, 4000, 3), np.uint8), 4, 4)
