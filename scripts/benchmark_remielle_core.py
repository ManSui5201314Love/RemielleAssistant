"""固定随机帧验证一致性，同时报告旧路径、兼容路径和 Remielle Core 的耗时。"""
from __future__ import annotations

import argparse
import json
import sys
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from time import perf_counter_ns

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from one_dragon.yolo.onnx_utils import scale_input_image_u
from remielle_core import vision


def old_bar(image: np.ndarray) -> int:
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY).mean(axis=0)
    gray = gray[np.where(~((gray >= 0) & (gray <= 30)))]
    hit = np.where((gray >= 90) & (gray <= 255))
    length = np.max(hit, initial=0) - np.min(hit, initial=gray.size + 1) + 1
    return int(max(length, 0) * 120 / gray.size) if gray.size else 0


def old_tensor(image: np.ndarray) -> np.ndarray:
    # 此基线专用 1920 × 1080 → 640 × 640，与旧版相同的左上对齐、精度和插值。
    padded = np.full((640, 640, 3), 114, np.uint8)
    resized = cv2.resize(image, (640, 360), interpolation=cv2.INTER_LINEAR)
    padded[:360, :, :] = resized
    result = np.empty((1, 3, 640, 640), dtype=np.float32)
    np.divide(padded.transpose(2, 0, 1), np.float32(255), out=result[0])
    return result


def measure(call: Callable, rounds: int) -> dict:
    for _ in range(20):
        call()
    samples = []
    for _ in range(rounds):
        start = perf_counter_ns()
        call()
        samples.append(perf_counter_ns() - start)
    tracemalloc.start()
    try:
        call()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    times = [round(float(value) / 1000, 3) for value in np.percentile(samples, [50, 95, 99])]
    return {'samples': rounds, 'p50_us': times[0], 'p95_us': times[1], 'p99_us': times[2], 'traced_peak_bytes': peak}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--two-cores', action='store_true', help='只把本次测试进程限制到两个逻辑处理器')
    options = parser.parse_args()
    if options.two_cores:
        import psutil

        process = psutil.Process()
        process.cpu_affinity(process.cpu_affinity()[:2])
        cv2.setNumThreads(1)
    rng = np.random.default_rng(20261218)
    scene = rng.integers(0, 256, (1080, 1920, 3), np.uint8)
    bar = scene[74:75, 379:564]
    expected_tensor = old_tensor(scene)
    expected_bar = old_bar(bar)
    original = vision.native
    results = {}
    try:
        for name in ('baseline', 'python', 'native'):
            vision.native = original if name == 'native' else None
            if name == 'native' and original is None:
                break

            def gauge(mode: str = name) -> int:
                return old_bar(bar) if mode == 'baseline' else vision.measure_bar(bar, 90, 255, 120, [0, 30])

            def tensor(mode: str = name) -> np.ndarray:
                return old_tensor(scene) if mode == 'baseline' else scale_input_image_u(scene, 640, 640)[0]

            if gauge() != expected_bar or not np.array_equal(tensor(), expected_tensor):
                raise RuntimeError(f'{name} 结果与基线不一致')
            results[name] = {'bar': measure(gauge, 10000), 'preprocess': measure(tensor, 400)}
    finally:
        vision.native = original
    print(json.dumps({'two_cores': options.two_cores, 'results': results}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
