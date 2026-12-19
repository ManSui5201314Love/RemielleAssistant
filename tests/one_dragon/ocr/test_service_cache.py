"""相同帧 OCR 请求合并，缓存保留完整参数、所有权及清理边界。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock, get_ident

import numpy as np
import pytest

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from one_dragon.base.matcher.ocr.ocr_service import OcrService
from one_dragon.utils import gpu_executor


class Matcher:
    def __init__(self):
        self.calls = 0

    def ocr(self, image, threshold, merge_line_distance):
        self.calls += 1
        return [OcrMatchResult(.95, 1, 1, 2, 2, data=f'{threshold}/{merge_line_distance}')]


@pytest.mark.parametrize('argument,value', [('threshold', .8), ('merge_line_distance', 10)])
def test_cache_respects_threshold_and_line_merge(argument, value):
    matcher = Matcher()
    service = OcrService(matcher)
    image = np.zeros((8, 8, 3), dtype=np.uint8)
    first = service.get_ocr_result_list(image)
    changed = service.get_ocr_result_list(image, **{argument: value})
    assert first[0].data != changed[0].data and matcher.calls == 2


def test_caller_cannot_modify_cached_result():
    service = OcrService(Matcher())
    image = np.zeros((8, 8, 3), dtype=np.uint8)
    result = service.get_ocr_result_list(image)
    result[0].data = '被调用方修改'
    result.clear()
    assert service.get_ocr_result_list(image)[0].data == '0/-1'


def test_cache_snapshots_mutable_crop_coordinates():
    service = OcrService(Matcher())
    image = np.zeros((20, 20, 3), dtype=np.uint8)
    rect = Rect(0, 0, 8, 8)
    service.get_ocr_result_list(image, rect=rect)
    rect.x1, rect.x2 = 10, 18
    service.get_ocr_result_list(image, rect=rect)
    assert service.ocr_matcher.calls == 2


def test_clear_cache_releases_retained_images_and_matcher_change_invalidates():
    service = OcrService(Matcher())
    image = np.zeros((8, 8, 3), dtype=np.uint8)
    service.get_ocr_result_list(image)
    service.clear_cache()
    assert not service._cache and not service._cache_list
    service.get_ocr_result_list(image)
    second = Matcher()
    service.ocr_matcher = second
    service.get_ocr_result_list(image)
    assert second.calls == 1


@pytest.mark.parametrize('failure', [False, True])
def test_concurrent_same_frame_runs_ocr_once_and_shares_failure(monkeypatch, failure):
    started, release, second_lookup = Event(), Event(), Event()
    class Slow(Matcher):
        def ocr(self, *args):
            self.calls += 1
            started.set()
            assert release.wait(3)
            if failure:
                raise ValueError('OCR 推理失败')
            return [OcrMatchResult(.95, 1, 1, 2, 2, data='真实结果')]
    matcher = Slow()
    service = OcrService(matcher)
    image = np.zeros((8, 8, 3), dtype=np.uint8)
    original = service._get_ocr_result_list_from_cache
    lookups, lookup_lock = [], Lock()
    def observed(*args, **kwargs):
        result = original(*args, **kwargs)
        with lookup_lock:
            lookups.append(result)
            if len(lookups) == 2:
                second_lookup.set()
        return result
    monkeypatch.setattr(service, '_get_ocr_result_list_from_cache', observed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.get_ocr_result_list, image)
        try:
            assert started.wait(3)
            second = pool.submit(service.get_ocr_result_list, image)
            assert second_lookup.wait(3)
        finally:
            release.set()
        if failure:
            for future in [first, second]:
                with pytest.raises(ValueError, match='OCR 推理失败'):
                    future.result(3)
        else:
            a, b = first.result(3), second.result(3)
            assert a[0].data == b[0].data == '真实结果' and a is not b and a[0] is not b[0]
    assert matcher.calls == 1
    if failure:
        with pytest.raises(ValueError):
            service.get_ocr_result_list(image)
        assert matcher.calls == 2


def test_clear_during_inference_does_not_restore_old_cache():
    started, release = Event(), Event()
    class Slow(Matcher):
        def ocr(self, *args):
            started.set()
            assert release.wait(3)
            return super().ocr(*args)
    service = OcrService(Slow())
    image = np.zeros((8, 8, 3), dtype=np.uint8)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(service.get_ocr_result_list, image)
        try:
            assert started.wait(3)
            service.clear_cache()
        finally:
            release.set()
        assert pending.result(3)
    assert not service._cache and not service._cache_list


def test_gpu_executor_does_not_wait_for_cpu_request_that_may_need_gpu(monkeypatch):
    started, release = Event(), Event()
    main_thread = get_ident()
    monkeypatch.setattr(gpu_executor, 'is_executor_thread', lambda: get_ident() == main_thread)
    class Slow(Matcher):
        def ocr(self, *args):
            if get_ident() != main_thread:
                started.set()
                assert release.wait(3)
            return super().ocr(*args)
    # 错误地等待 CPU Future 时立即报错，避免失败测试本身锁死执行器。
    import one_dragon.base.matcher.ocr.ocr_service as module
    original_future = module.Future
    class GuardedFuture(original_future):
        def result(self, timeout=None):
            assert get_ident() != main_thread, 'GPU 线程不能等待 CPU 识别请求'
            return super().result(timeout)
    monkeypatch.setattr(module, 'Future', GuardedFuture)
    matcher = Slow()
    service = OcrService(matcher)
    image = np.zeros((8, 8, 3), dtype=np.uint8)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(service.get_ocr_result_list, image)
        try:
            assert started.wait(3)
            assert service.get_ocr_result_list(image)
        finally:
            release.set()
        assert first.result(3)
    assert matcher.calls == 2


def test_fifo_eviction_and_zero_cache_remain_bounded():
    matcher = Matcher()
    service = OcrService(matcher, max_cache_size=2)
    frames = [np.zeros((8, 8, 3), dtype=np.uint8) for _ in range(4)]
    for frame in frames:
        service.get_ocr_result_list(frame)
    assert len(service._cache_list) == 2 and len(service._cache) == 2
    assert all(entry.image is frames[2] or entry.image is frames[3] for entry in service._cache_list)
    service.max_cache_size = 0
    service.get_ocr_result_list(frames[0])
    assert not service._cache and not service._cache_list
