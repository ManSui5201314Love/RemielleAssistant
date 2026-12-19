"""有界读取本地 PMX 2.0 / 2.1 的网格和材质，不执行模型脚本或加载外部插件。"""
from __future__ import annotations

import struct
from collections.abc import Callable
from pathlib import Path, PureWindowsPath

import numpy as np

from remielle_core.vision import native


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        if self.take(4) != b'PMX ' or round(struct.unpack('<f', self.take(4))[0], 3) not in (2.0, 2.1):
            raise ValueError('需要 PMX 2.0 或 2.1 模型')
        header = self.take(self.byte())
        if (len(header) != 8 or header[0] > 1 or header[1] > 4
                or any(size not in (1, 2, 4) for size in header[2:])):
            raise ValueError('模型头无效')
        self.encoding = 'utf-8' if header[0] else 'utf-16-le'
        self.uv, self.vi, self.ti, self.bi = header[1], header[2], header[3], header[5]

    def take(self, size: int) -> bytes:
        start = self.pos
        self.pos += size
        if size < 0 or self.pos > len(self.data):
            raise ValueError('模型数据不完整')
        return self.data[start:self.pos]

    def byte(self) -> int:
        return self.take(1)[0]

    def count(self, maximum: int) -> int:
        size = int.from_bytes(self.take(4), 'little', signed=True)
        if not 0 <= size <= maximum:
            raise ValueError('模型数据超出预览限制')
        return size

    def string(self) -> str:
        return self.take(self.count(1024 * 1024)).decode(self.encoding)

    def mesh(self) -> tuple[np.ndarray, np.ndarray]:
        for _ in range(4):
            self.string()
        count = self.count(300000)
        if count < 3:
            raise ValueError('模型缺少顶点')
        packed = bytearray(count * 32)
        weights = (self.bi, self.bi * 2 + 4, self.bi * 4 + 16, self.bi * 2 + 40, self.bi * 4 + 16)
        for i in range(count):
            packed[i*32:(i+1)*32] = self.take(32)
            self.take(self.uv * 16)
            kind = self.byte()
            if kind >= len(weights):
                raise ValueError('不支持这种顶点权重')
            self.take(weights[kind] + 4)
        vertices = np.frombuffer(packed, dtype='<f4').reshape(-1, 8)
        if not np.isfinite(vertices).all() or np.max(np.abs(vertices)) > 1e5:
            raise ValueError('无效顶点')
        length = self.count(1200000)
        faces = np.frombuffer(self.take(length * self.vi), dtype=f'<u{self.vi}').astype(np.int32)
        if not length or length % 3 or faces.min() < 0 or faces.max() >= count:
            raise ValueError('模型面索引无效')
        return vertices, faces

    def materials(self, count: int) -> list[tuple[str, np.ndarray, int]]:
        textures = [self.string() for _ in range(self.count(512))]
        items = []
        for _ in range(self.count(512)):
            self.string()
            self.string()
            rgba = np.frombuffer(self.take(16), '<f4')
            self.take(28 + 1 + 20)
            idx = int.from_bytes(self.take(self.ti), 'little', signed=True)
            if not -1 <= idx < len(textures) or not np.isfinite(rgba).all():
                raise ValueError('模型材质无效')
            self.take(self.ti + 1)
            self.take(1 if self.byte() else self.ti)
            self.string()
            length = self.count(count)
            if length % 3:
                raise ValueError('材质面数无效')
            items.append((textures[idx] if idx >= 0 else '', np.clip(rgba, 0, 1), length))
            count -= length
        if count:
            raise ValueError('材质未覆盖全部网格')
        return items


def texture_path(folder: Path, name: str) -> Path:
    path = PureWindowsPath(name)
    if (path.anchor or not path.parts or any(p == '..' or ':' in p or p.endswith((' ', '.'))
            or PureWindowsPath(p).is_reserved() for p in path.parts)
            or path.suffix.lower() not in {'.bmp', '.png', '.tga', '.jpg', '.jpeg', '.webp'}):
        raise ValueError('仅允许模型目录内的本地贴图')
    target = folder.joinpath(*path.parts)
    if target.resolve(strict=True) != target or not target.is_relative_to(folder):
        raise ValueError('贴图指向模型目录之外')
    return target


def render(path: Path, texture: Callable[[Path], np.ndarray], *, bust: bool, angle: int = 0,
           cancelled: Callable[[], bool] = lambda: False) -> np.ndarray:
    """从正面或侧面独立投影，按材质取样，返回透明 RGBA 静态预览。"""
    if native is None or not hasattr(native, 'paint_layer'):
        raise ValueError('当前运行环境缺少 3D 预览模块')
    if (path.suffix.lower() != '.pmx' or not path.is_absolute() or str(path).startswith(('\\\\', '//'))
            or path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 48 * 1024 * 1024):
        raise ValueError('请选择小于 48 MB 的本地 PMX 文件')
    with path.open('rb') as stream:
        reader = _Reader(stream.read(48 * 1024 * 1024))
    mesh, faces = reader.mesh()
    materials = reader.materials(len(faces))
    size = 640 if bust else 512
    v = np.empty((len(mesh), 6), dtype=np.float32)
    a = np.deg2rad(angle)
    x, y, z = mesh[:, 0], mesh[:, 1], mesh[:, 2]
    cx = np.median(x)
    cz = np.median(z)
    v[:, 0] = (x - cx) * np.cos(a) + (z - cz) * np.sin(a)
    v[:, 2] = (z - cz) * np.cos(a) - (x - cx) * np.sin(a)
    # 以躯干高度定焦，避免宽大的羽翼让面部缩成一个点。
    low, high = np.percentile(y, (.5, 99.5))
    if high - low < 1e-5:
        raise ValueError('无法确定模型高度')
    scale = size * (2.05 if bust else .91) / (high - low)
    v[:, 0] = size * .5 + v[:, 0] * scale
    v[:, 1] = size * .05 + (high - y) * scale
    v[:, 3:5] = mesh[:, 6:8]
    v[:, 5] = np.clip(.87 + mesh[:, 4] * .08 - mesh[:, 5] * .13, .72, 1.04)
    image = np.zeros((size, size, 4), dtype=np.uint8)
    depth = np.full((size, size), np.inf, dtype=np.float32)
    start = 0
    cache = {}
    total = 0
    for name, rgba, length in materials:
        if cancelled():
            raise InterruptedError()
        end = start + length
        if length and rgba[3] > .01:
            if name:
                if name not in cache:
                    sample = texture(texture_path(path.parent, name))
                    total += sample.nbytes
                    if total > 128 * 1024 * 1024:
                        raise ValueError('模型贴图超出内存预算')
                    cache[name] = sample
                pixels = cache[name]
            else:
                pixels = np.array([[[*(rgba[:3] * 255), 255]]], dtype=np.uint8)
            native.paint_layer(image, depth, v, faces[start:end], pixels, float(rgba[3]))
        start = end
    if not image[:, :, 3].any():
        raise ValueError('模型没有可见材质')
    return image
