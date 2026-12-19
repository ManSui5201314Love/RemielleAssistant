import time
from concurrent.futures import Future
from copy import deepcopy
from dataclasses import dataclass, replace
from threading import RLock

import cv2
import numpy as np
from cv2.typing import MatLike

from one_dragon.base.geometry.rectangle import Rect
from one_dragon.base.matcher.match_result import MatchResultList
from one_dragon.base.matcher.ocr.ocr_match_result import OcrMatchResult
from one_dragon.base.matcher.ocr.ocr_matcher import OcrMatcher
from one_dragon.utils import cal_utils, cv2_utils, gpu_executor, str_utils
from one_dragon.utils.i18_utils import gt
from one_dragon.utils.log_utils import log


@dataclass(frozen=True)
class OcrCacheEntry:
    """OCR缓存条目"""
    image_id: int  # 图片在内存中的ID
    image: MatLike  # 将图片也缓存起来 防止旧图片没引用被回收 导致出现新图片ID与旧图片重复
    ocr_result_list: list[OcrMatchResult]  # OCR识别结果
    create_time: float  # 创建时间
    color_range: list[list[int]] | None  # 颜色范围
    rect: Rect | None = None  # 识别区域
    crop_first: bool = True  # 先裁剪再识别 用于从连续文本中只提取特定区域的文本
    threshold: float = 0
    merge_line_distance: float = -1


class OcrService:
    """
    OCR服务
    - 提供缓存
    - 合并同帧同参数的并发请求，避免重复推理

    缺点：
    - 全图识别后，识别得到的文本无法按选定区域进行精准切割。
      - 例如 [图标]真实文本，会将图标错误识别成某些文本拼在一起，无法通过选择区域精准识别真实文本部分.
    """

    def __init__(
        self,
        ocr_matcher: OcrMatcher,
        max_cache_size: int = 5,
    ):
        """
        初始化OCR服务

        Args:
            ocr_matcher: OCR匹配器实例
            max_cache_size: 最大缓存条目数
        """
        self._ocr_matcher: OcrMatcher = ocr_matcher
        self.max_cache_size = max_cache_size
        self._cache_lock: RLock = RLock()
        self._cache_generation: int = 0
        self._pending: list[tuple[OcrCacheEntry, Future[list[OcrMatchResult]]]] = []

        # 缓存存储：key=图片ID，value为缓存条目
        self._cache: dict[int, list[OcrCacheEntry]] = {}
        self._cache_list: list[OcrCacheEntry] = []

    @property
    def ocr_matcher(self) -> OcrMatcher:
        return self._ocr_matcher

    @ocr_matcher.setter
    def ocr_matcher(self, value: OcrMatcher) -> None:
        with self._cache_lock:
            if value is not self._ocr_matcher:
                self._ocr_matcher = value
                self.clear_cache()

    def _clean_expired_cache(self) -> None:
        """
        清除过期缓存
        Returns:

        """
        with self._cache_lock:
            while len(self._cache_list) > self.max_cache_size:
                oldest_entry = self._cache_list.pop(0)
                image_id = oldest_entry.image_id
                remaining = [entry for entry in self._cache.get(image_id, []) if entry is not oldest_entry]
                if remaining:
                    self._cache[image_id] = remaining
                else:
                    self._cache.pop(image_id, None)

    @staticmethod
    def _same_request(entry: OcrCacheEntry, image: MatLike, color_range: list[list[int]] | None,
                      rect: Rect | None, crop_first: bool, threshold: float, merge_line_distance: float) -> bool:
        """完整参数决定缓存身份；后裁剪查询可以共用全图推理。"""
        return (entry.image is image and entry.color_range == color_range and entry.crop_first == crop_first
                and (not crop_first or entry.rect == rect) and entry.threshold == threshold
                and entry.merge_line_distance == merge_line_distance)

    def _apply_color_filter(self, image: MatLike, color_range: list[list[int]]) -> MatLike:
        """
        应用颜色过滤，最后返回RGB格式的黑白图，用于OCR。
        不返回原图颜色是因为，如果使用黑色过滤，最后得到会是一个全黑的图片，无法进行识别。

        Args:
            image: 输入图片
            color_range: 颜色范围 [[lower], [upper]]

        Returns:
            过滤后的图片

        Raises:
            ValueError: 颜色过滤配置格式有误或某通道下界高于上界时抛出 附带具体配置 方便定位问题
                （否则只会表现为「未能识别当前画面」，让人误以为字体/分辨率/代码过时）
        """
        if color_range is None:
            return image

        if (not isinstance(color_range, (list, tuple)) or len(color_range) != 2
                or not all(isinstance(bound, (list, tuple)) for bound in color_range)):
            raise ValueError(f'颜色过滤配置格式有误 应为 [[下界],[上界]] 实际 {color_range}')

        image_channels: int = image.shape[2] if image.ndim == 3 else 1
        if len(color_range[0]) != image_channels or len(color_range[1]) != image_channels:
            raise ValueError(
                f'颜色过滤配置的通道数与图片不匹配 图片为 {image_channels} 通道 '
                f'下界 {color_range[0]} 上界 {color_range[1]} 请检查画面配置里该区域的 color_range'
            )

        try:
            lower_bound: np.ndarray = np.array(color_range[0])
            upper_bound: np.ndarray = np.array(color_range[1])
            mask = cv2.inRange(image, lower_bound, upper_bound)
        except Exception as e:
            raise ValueError(
                f'颜色过滤执行失败 下界 {color_range[0]} 上界 {color_range[1]} '
                f'请检查画面配置里该区域的 color_range 原始错误 {e}'
            ) from e
        if np.any(lower_bound.ravel() > upper_bound.ravel()):
            raise ValueError(
                f'颜色过滤配置的下界不能高于上界 下界 {color_range[0]} 上界 {color_range[1]} '
                f'请检查画面配置里该区域的 color_range'
            )
        return cv2.cvtColor(mask, cv2.COLOR_GRAY2RGB)

    def _get_ocr_result_list_from_cache(
        self,
        image: MatLike,
        color_range: list[list[int]] | None = None,
        rect: Rect | None = None,
        crop_first: bool = True,
        threshold: float = 0,
        merge_line_distance: float = -1,
    ) -> OcrCacheEntry | None:
        """
        从缓存中获取OCR结果
        Args:
            image: 输入图片
            color_range: 颜色范围过滤 [[lower], [upper]]
            rect: 指定区域。识别结果后，筛选在指定区域中出现的结果，即文本所在的矩形有70%以上在指定区域内
            crop_first: 先裁剪再识别 用于从连续文本中只提取特定区域的文本

        Returns:
            缓存条目
        """
        with self._cache_lock:
            return next((entry for entry in self._cache.get(id(image), [])
                         if self._same_request(entry, image, color_range, rect, crop_first, threshold, merge_line_distance)), None)

    def _recognize(self, request: OcrCacheEntry, matcher: OcrMatcher) -> list[OcrMatchResult]:
        """锁外推理，使用参数快照与当前识别器，避免阻塞 GPU 执行线程。"""
        processed_image = self._apply_color_filter(request.image, request.color_range)
        if not request.crop_first or request.rect is None:
            return matcher.ocr(processed_image, request.threshold, request.merge_line_distance)
        crop_image, crop_rect = cv2_utils.crop_image(processed_image, request.rect)
        bus = getattr(matcher, 'debug_trace_bus', None)
        if bus is not None:
            parent_x, parent_y = bus.crop_offset
            bus.set_crop_offset(parent_x + crop_rect.x1, parent_y + crop_rect.y1)
        try:
            results = matcher.ocr(crop_image, request.threshold, request.merge_line_distance)
        finally:
            if bus is not None:
                bus.reset_crop_offset()
        for result in results:
            result.add_offset(crop_rect.left_top)
        return results

    def get_ocr_result_list(
        self,
        image: MatLike,
        color_range: list[list[int]] | None = None,
        rect: Rect | None = None,
        crop_first: bool = True,
        threshold: float = 0,
        merge_line_distance: float = -1,
    ) -> list[OcrMatchResult]:
        """
        获取全图OCR结果，优先从缓存获取

        Args:
            image: 输入图片
            color_range: 颜色范围过滤 [[lower], [upper]]
            rect: 指定区域。识别结果后，筛选在指定区域中出现的结果，即文本所在的矩形有70%以上在指定区域内
            crop_first: 先裁剪再识别 用于从连续文本中只提取指定区域的文本
            threshold: OCR阈值
            merge_line_distance: 行合并距离

        Returns:
            ocr_result_list: OCR识别结果列表
        """
        color_range, rect = deepcopy(color_range), deepcopy(rect)
        with self._cache_lock:
            cached = self._get_ocr_result_list_from_cache(image, color_range, rect, crop_first, threshold, merge_line_distance)
            pending = next((future for entry, future in self._pending
                            if self._same_request(entry, image, color_range, rect, crop_first, threshold, merge_line_distance)), None)
            # GPU 线程不能等待可能正排队使用 GPU 的 CPU 请求，否则会互相等待。
            owner = cached is None and (pending is None or gpu_executor.is_executor_thread())
            if owner:
                pending = Future()
                request = OcrCacheEntry(id(image), image, [], time.time(), color_range, rect, crop_first,
                                        threshold, merge_line_distance)
                self._pending.append((request, pending))
                generation, matcher = self._cache_generation, self._ocr_matcher
        if cached is not None:
            shared_result = cached.ocr_result_list
        elif not owner:
            shared_result = pending.result()
        else:
            try:
                shared_result = self._recognize(request, matcher)
            except BaseException as error:
                # 所有等待者收到同一失败，不缓存失败，也不吞掉原异常。
                with self._cache_lock:
                    self._pending = [(entry, future) for entry, future in self._pending if future is not pending]
                pending.set_exception(error)
                raise
            with self._cache_lock:
                if generation == self._cache_generation:
                    entry = replace(request, ocr_result_list=shared_result)
                    self._cache.setdefault(id(image), []).append(entry)
                    self._cache_list.append(entry)
                    self._clean_expired_cache()
                self._pending = [(entry, future) for entry, future in self._pending if future is not pending]
            pending.set_result(shared_result)
        # 坐标和结果列表由调用方独立持有，不污染后续缓存或并发等待者。
        ocr_result_list = deepcopy(shared_result)

        if rect is not None:
            # 过滤出指定区域内的结果
            area_result_list: list[OcrMatchResult] = []

            for ocr_result in ocr_result_list:
                # 检查匹配结果是否和指定区域重叠
                if cal_utils.cal_overlap_percent(ocr_result.rect, rect, base=ocr_result.rect) > 0.7:
                    area_result_list.append(ocr_result)

            return area_result_list
        else:
            return ocr_result_list

    def get_ocr_result_map(
        self,
        image: MatLike,
        color_range: list[list[int]] | None = None,
        rect: Rect | None = None,
        crop_first: bool = True,
        threshold: float = 0,
        merge_line_distance: float = -1,
    ) -> dict[str, MatchResultList]:
        """"
        获取全图OCR结果，优先从缓存获取

        Args:
            image: 输入图片
            color_range: 颜色范围过滤 [[lower], [upper]]
            rect: 指定区域。识别结果后，筛选在指定区域中出现的结果，即文本所在的矩形有70%以上在指定区域内
            crop_first: 先裁剪再识别 用于从连续文本中只提取特定区域的文本
            threshold: OCR阈值
            merge_line_distance: 行合并距离

        Returns:
            ocr_result_map: key=识别文本 value=识别结果列表
        """
        ocr_result_list = self.get_ocr_result_list(
            image=image,
            color_range=color_range,
            rect=rect,
            crop_first=crop_first,
            threshold=threshold,
            merge_line_distance=merge_line_distance
        )
        return self.convert_list_to_map(ocr_result_list)

    def convert_list_to_map(self, ocr_result_list: list[OcrMatchResult]) -> dict[str, MatchResultList]:
        """
        转换OCR识别结果 list -> map
        Args:
            ocr_result_list: OCR识别结果列表

        Returns:
            ocr_result_map: key=识别文本 value=识别结果列表
        """
        result_map: dict[str, MatchResultList] = {}
        for mr in ocr_result_list:
            word: str = mr.data
            if word not in result_map:
                result_map[word] = MatchResultList(only_best=False)
            result_map[word].append(mr, auto_merge=False)
        return result_map

    def find_text_in_area(
        self,
        image: MatLike,
        rect: Rect,
        crop_first: bool,
        target_text: str,
        color_range: list[list[int]] = None,
        threshold: float = 0.6
    ) -> bool:
        """
        在指定区域内查找目标文本

        Args:
            image: 输入图片
            rect: 目标区域
            crop_first: 先裁剪再识别 用于从连续文本中只提取特定区域的文本
            target_text: 要查找的文本
            color_range: 颜色范围过滤
            threshold: 文本匹配阈值

        Returns:
            是否找到目标文本
        """
        ocr_result_list: list[OcrMatchResult] = self.get_ocr_result_list(
            image=image,
            rect=rect,
            crop_first=crop_first,
            color_range=color_range,
        )
        ocr_word_list: list[str] = [i.data for i in ocr_result_list]

        target_word = gt(target_text, 'game')
        target_idx = str_utils.find_best_match_by_difflib(target_word, ocr_word_list, cutoff=threshold)
        return target_idx is not None and target_idx >= 0

    def clear_cache(self) -> None:
        """清空所有缓存"""
        with self._cache_lock:
            self._cache_generation += 1
            self._cache.clear()
            self._cache_list.clear()
            self._pending.clear()
        log.debug("OCR缓存已清空")
