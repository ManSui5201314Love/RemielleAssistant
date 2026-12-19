"""视觉计算入口。原生扩展随发行包提供，源码未编译时走等价的 NumPy 路径。"""
from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from functools import lru_cache
from importlib import import_module
from types import ModuleType

import cv2
import numpy as np


def _load() -> ModuleType | None:
    mode = os.environ.get('REMIELLE_CORE', 'auto').lower()
    if mode == 'python':
        return None
    try:
        module = import_module('remielle_core._native')
        if (getattr(module, 'API_VERSION', None) != 2 or not all(
                callable(getattr(module, name, None)) for name in ('measure_gray', 'pack_rgb', 'color_span', 'nms_sorted'))):
            raise ImportError('Remielle Core 接口版本不匹配')
        return module
    except (ImportError, OSError) as exc:
        if mode == 'native':
            raise
        if not isinstance(exc, ModuleNotFoundError) or exc.name != 'remielle_core._native':
            logging.getLogger(__name__).warning('Remielle Core 无法加载，改用兼容计算：%s', exc)
        return None


native = _load()
_MAX_PIXELS = 4096 * 4096


def backend() -> str:
    return 'native' if native is not None else 'python'


def python_bar(gray: np.ndarray, low: int, high: int, maximum: int,
               split: Sequence[int] | None, background: bool) -> int:
    """已转灰度的小块。单行直接取视图，分隔条不计入分母。"""
    values = gray[0] if gray.shape[0] == 1 else gray.mean(axis=0)
    if split is not None:
        values = values[(values < split[0]) | (values > split[1])]
    width = values.size
    if not width:
        return 0
    mask = (values >= low) & (values <= high)
    if background:
        # 最左是背景时用总长减背景跨度，否则取前景跨度。
        if mask[0]:
            return int(mask[::-1].argmax()) * maximum // width
        mask = ~mask
    if not mask.any():
        return 0
    length = width - int(mask.argmax()) - int(mask[::-1].argmax())
    return length * maximum // width


def measure_bar(rgb: np.ndarray, low: int, high: int, maximum: int,
                split: Sequence[int] | None = None, background: bool = False) -> int:
    """使用 OpenCV 原来的灰度舍入规则，再测首尾跨度。"""
    if not rgb.size:
        return 0
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if native is not None and gray.dtype == np.uint8:
        a, b = split if split is not None else (-1, -1)
        return native.measure_gray(gray, low, high, maximum, a, b, background)
    return python_bar(gray, low, high, maximum, split, background)


@lru_cache(maxsize=128)
def _hsv_limits(center: tuple[int, ...], delta: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """OpenCV 的色相周期是 180，半径达到 90 时覆盖全部色相。"""
    h, s, v = map(int, center)
    dh, ds, dv = map(int, delta)
    lo, hi = (0, 179) if dh >= 90 else ((h - dh) % 180, (h + dh) % 180)
    return (lo, max(0, s - ds), max(0, v - dv)), (hi, min(255, s + ds), min(255, v + dv))


def color_span(rgb: np.ndarray, maximum: int, hsv: Sequence[int] | None = None,
               diff: Sequence[int] | None = None, lower: Sequence[int] | None = None,
               upper: Sequence[int] | None = None) -> int:
    """按有命中像素的最左和最右列折算状态值，空裁剪或无命中返回 0。"""
    if not rgb.size:
        return 0
    if hsv is not None and diff is not None:
        pixels = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        low, high = _hsv_limits(tuple(hsv), tuple(diff))
    elif lower is not None and upper is not None:
        pixels = rgb
        low, high = tuple(map(int, lower)), tuple(map(int, upper))
        if any(a > b for a, b in zip(low, high, strict=True)):
            return 0
    else:
        return maximum
    if native is not None and pixels.dtype == np.uint8:
        return native.color_span(np.ascontiguousarray(pixels), low, high, maximum)
    if low[0] <= high[0]:
        mask = cv2.inRange(pixels, low, high)
    else:
        mask = cv2.bitwise_or(cv2.inRange(pixels, low, (179, *high[1:])),
                              cv2.inRange(pixels, (0, *low[1:]), high))
    return cv2.boundingRect(mask)[2] * maximum // pixels.shape[1]


def pack_rgb(image: np.ndarray, width: int, height: int) -> np.ndarray:
    """将已缩放 RGB 写入独立的 NCHW float32 缓冲区，右、下补 114。"""
    if (image.ndim != 3 or image.shape[2] != 3 or not 0 < image.shape[0] <= height
            or not 0 < image.shape[1] <= width or int(width) * int(height) > _MAX_PIXELS):
        raise ValueError('图片与模型输入尺寸不匹配或超出像素上限')
    if native is not None and image.dtype == np.uint8 and image.flags.c_contiguous:
        return native.pack_rgb(image, width, height)
    h, w = image.shape[:2]
    result = np.empty((1, 3, height, width), dtype=np.float32)
    if h < height:
        result[0, :, h:, :].fill(np.float32(114 / 255))
    if w < width:
        result[0, :, :h, w:].fill(np.float32(114 / 255))
    np.divide(image.transpose(2, 0, 1), np.float32(255), out=result[0, :, :h, :w])
    return result


def self_check() -> dict[str, str]:
    """可在无桌面、无游戏、无模型、无网络时验证已安装的计算模块。"""
    rgb = np.array([[[255, 255, 255], [0, 0, 0], [40, 40, 40]]], dtype=np.uint8)
    tensor = pack_rgb(rgb, 4, 1)
    if (measure_bar(rgb, 90, 255, 120, (0, 30)) != 60
            or tensor.shape != (1, 3, 1, 4) or tensor[0, 1, 0, 3] != np.float32(114 / 255)):
        raise RuntimeError('Remielle Core 视觉计算自检失败')
    if color_span(rgb, 120, lower=(30, 30, 30), upper=(60, 60, 60)) != 40:
        raise RuntimeError('彩色状态条自检失败')
    if native is not None and native.nms_sorted(np.ones((2, 4), np.float32), 0.5) != [0]:
        raise RuntimeError('候选框筛选自检失败')
    return {'backend': backend(), 'status': 'ok'}
