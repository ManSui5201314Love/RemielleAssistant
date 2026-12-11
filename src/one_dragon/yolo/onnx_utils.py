from collections.abc import Sequence
from typing import Protocol, TypeVar

import cv2
import numpy as np
from cv2.typing import MatLike


class ImageFrame(Protocol):
    """两类模型结果共用的图像与时间信息。"""

    raw_image: MatLike
    run_time: float


Frame = TypeVar('Frame', bound=ImageFrame)


def keep_recent_frames(frames: list[Frame], current_time: float, keep_seconds: float) -> list[Frame]:
    """按时间和 32 MiB 图像预算保留最新帧，至少保留当前结果。"""
    kept: list[Frame] = []
    image_ids: set[int] = set()
    image_bytes = 0
    for frame in reversed(frames):
        if current_time - frame.run_time > keep_seconds:
            continue
        identity = id(frame.raw_image)
        size = 0 if identity in image_ids else frame.raw_image.nbytes
        if kept and image_bytes + size > 32 * 1024 * 1024:
            break
        kept.append(frame)
        image_ids.add(identity)
        image_bytes += size
    return list(reversed(kept))


def single_batch_output(outputs: Sequence[np.ndarray], expected_rank: int) -> np.ndarray:
    """验证单帧模型输出，只移除批次轴，保留类别与候选轴。"""
    if not outputs or not isinstance(outputs[0], np.ndarray):
        raise ValueError('模型输出缺少数值张量')
    values = outputs[0]
    if values.ndim != expected_rank or values.shape[0] != 1:
        raise ValueError('模型输出维数或批次数不符合单帧识别要求')
    if not (np.issubdtype(values.dtype, np.floating) or np.issubdtype(values.dtype, np.integer)):
        raise ValueError('模型输出必须是实数张量')
    if not np.isfinite(values).all():
        raise ValueError('模型输出包含非有限数值')
    return values[0]


def scale_input_image_u(image: MatLike, onnx_input_width: int, onnx_input_height: int) -> tuple[np.ndarray, int, int]:
    """
    按照 ultralytics 的方式，将图片缩放至模型使用的大小
    参考 https://github.com/orgs/ultralytics/discussions/6994?sort=new#discussioncomment-8382661
    :param image: 输入的图片 RBG通道
    :param onnx_input_width: 模型需要的图片宽度
    :param onnx_input_height: 模型需要的图片高度
    :return: 缩放后的图片 RGB通道
    """
    if not isinstance(image, np.ndarray) or image.ndim != 3 or image.shape[2] != 3 or min(image.shape[:2]) <= 0:
        raise ValueError('输入图片必须是非空 RGB 三通道数组')
    if onnx_input_width <= 0 or onnx_input_height <= 0:
        raise ValueError('模型输入尺寸必须为正数')
    img_height, img_width = image.shape[:2]

    # 将图像缩放到模型的输入尺寸中较短的一边
    min_scale = min(onnx_input_height / img_height, onnx_input_width / img_width)

    # 未进行padding之前的尺寸
    scale_height = int(round(img_height * min_scale))
    scale_width = int(round(img_width * min_scale))

    # 缩放到目标尺寸
    if onnx_input_height != img_height or onnx_input_width != img_width:  # 需要缩放
        input_img = np.full(shape=(onnx_input_height, onnx_input_width, 3),
                            fill_value=114, dtype=np.uint8)
        scale_img = cv2.resize(image, (scale_width, scale_height), interpolation=cv2.INTER_LINEAR)
        input_img[0:scale_height, 0:scale_width, :] = scale_img
    else:
        input_img = image

    # 直接写入连续 float32 输出，避免 float64 临时数组和后端再次复制。
    input_tensor = np.empty((1, 3, onnx_input_height, onnx_input_width), dtype=np.float32)
    np.divide(input_img.transpose(2, 0, 1), np.float32(255.0), out=input_tensor[0])

    return input_tensor, scale_height, scale_width
