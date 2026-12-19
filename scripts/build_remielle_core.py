"""构建 Remielle Core。仅开发机和发行流水线需要 CMake、C++ 与 pybind11。"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'src' / 'remielle_core'


def cmake_path() -> str:
    if found := shutil.which('cmake'):
        return found
    if os.name == 'nt':
        vswhere = Path(os.environ.get('PROGRAMFILES(X86)', 'C:/Program Files (x86)')) / (
            'Microsoft Visual Studio/Installer/vswhere.exe')
        if vswhere.is_file():
            paths = subprocess.check_output([
                str(vswhere), '-products', '*', '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
                '-find', r'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe', '-utf8',
            ], encoding='utf-8').splitlines()
            if paths and Path(paths[0]).is_file():
                return paths[0]
    raise RuntimeError('发行构建需要 CMake 和 C++20 编译器')


def build(output: Path) -> Path:
    import pybind11

    cmake = cmake_path()
    directory = ROOT / 'build' / 'remielle_core' / sys.implementation.cache_tag
    subprocess.run([cmake, '-S', str(ROOT / 'native/remielle_core'), '-B', str(directory),
                    f'-DPython_EXECUTABLE={sys.executable}', f'-Dpybind11_DIR={pybind11.get_cmake_dir()}',
                    '-DCMAKE_BUILD_TYPE=Release'], check=True)
    subprocess.run([cmake, '--build', str(directory), '--config', 'Release', '--parallel', '2'], check=True)
    output.mkdir(exist_ok=True, parents=True)
    # 在同一磁盘临时安装并用独立进程加载，验证成功后才替换旧文件。
    with tempfile.TemporaryDirectory(dir=output, prefix='.stage-') as temporary:
        subprocess.run([cmake, '--install', str(directory), '--config', 'Release', '--prefix', temporary], check=True)
        binary = Path(temporary) / ('_native' + sysconfig.get_config_var('EXT_SUFFIX'))
        if not binary.is_file():
            raise RuntimeError('未生成与当前 Python 对应的 Remielle Core 扩展')
        subprocess.run([sys.executable, '-I', '-c', """
import sys
sys.path.insert(0, sys.argv[1])
import _native as core
import numpy as np
assert core.API_VERSION == 2
image = np.zeros((3, 3, 4), np.uint8)
vertices = np.array([[0, 0, 0, 0, 0, 1], [3, 0, 0, 0, 0, 1], [0, 3, 0, 0, 0, 1]], np.float32)
core.paint_layer(image, np.ones((3, 3), np.float32), vertices, np.arange(3, dtype=np.int32),
                 np.full((1, 1, 4), 255, np.uint8), 1.0)
assert image[0, 0, 3] == 255 and image[2, 2, 3] == 0
assert core.color_span(np.zeros((1, 2, 3), np.uint8), (0, 0, 0), (1, 1, 1), 100) == 100
assert core.nms_sorted(np.array([[0, 0, 2, 2], [0, 0, 2, 2]], np.float32), .5) == [0]
assert core.measure_gray(np.array([[200, 30, 60]], np.uint8), 90, 255, 120, 0, 30, False) == 60
t = core.pack_rgb(np.array([[[255, 0, 128]]], np.uint8), 2, 1)
assert t.shape == (1, 3, 1, 2) and t[0, 0, 0, 0] == 1 and t[0, 1, 0, 1] == np.float32(114/255)
""", temporary], check=True)
        target = output / binary.name
        binary.replace(target)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=PACKAGE)
    print(build(parser.parse_args().output.resolve()))
