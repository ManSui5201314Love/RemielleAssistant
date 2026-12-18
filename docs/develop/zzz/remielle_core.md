# Remielle Core · 蕾米埃尔原生运行核心

0.90.0 的第一批 C++20 实现负责两个频繁调用的视觉计算。普通用户使用自带运行环境的安装版或便携版。编译器、CMake 和 pybind11 只出现在开发机与构建流水线。

## 把计算放在哪里

| 路径 | 本次改动 | 保持不变的部分 |
| --- | --- | --- |
| 代理人能量条和灰度状态条 | 单遍计算列和、排除分隔线、确定首尾跨度，空裁切或全分隔返回 0 | 模板定位、OpenCV 灰度舍入、颜色阈值、战斗决策 |
| 分类和检测的图像预处理 | 一次写入独立的连续 float32 张量，直接填充右边与底部，省去中间补边图 | OpenCV 等比缩放、RGB 顺序、114 填充值、ONNX 推理和结果解释 |

`native/remielle_core/vision.hpp` 的 C++ 接口使用只读字节视图和调用者提供的输出缓冲，不依赖游戏、账号或界面。`bindings.cpp` 验证类型、维数、连续性和大小。调用期间由绑定持有数组，返回后核心不保存指针。大图整理期间释放 GIL，小条计算避免额外切换线程。不能在调用期间从其他线程改写输入。

`src/remielle_core/vision.py` 提供业务入口。原生模块缺失、接口不匹配或系统无法加载时，默认使用兼容实现。非连续、广播及其他支持的数据类型也采用兼容路径。核心不会自行安装依赖或联网。计算阶段的真实错误直接上报。模型目标尺寸必须为正，像素总量不超过 4096 × 4096，缩放后两边至少各占一个像素。

## 本机对照

这组数据来自同一台 Windows x64 开发机、Python 3.11.9、MSVC 2022 Release。固定随机输入，先断言输出逐值一致，再预热 20 次。状态条使用实际模板尺寸 185 × 1，测 10,000 次。图像预处理从 1920 × 1080 到 640 × 640，包含 OpenCV 缩放，测 400 次。表中为单次耗时，顺序均为 P50 / P95 / P99。

| 场景 | 原实现 | 优化后的 Python 路径 | Remielle Core |
| --- | ---: | ---: | ---: |
| 常规 · 状态条 µs | 15.0 / 26.6 / 61.0 | 6.8 / 15.2 / 45.4 | 1.9 / 3.2 / 3.9 |
| 常规 · 图像预处理 ms | 2.287 / 2.771 / 2.938 | 1.881 / 2.275 / 2.496 | 1.547 / 1.904 / 2.159 |
| 两个逻辑处理器 · 状态条 µs | 15.2 / 26.3 / 48.6 | 6.6 / 11.8 / 23.6 | 1.9 / 3.4 / 4.6 |
| 两个逻辑处理器 · 图像预处理 ms | 2.691 / 3.673 / 4.349 | 2.263 / 3.139 / 3.632 | 1.934 / 2.559 / 2.948 |

图像预处理单次调用的 `tracemalloc` 峰值分别为 6,869,780、5,641,076、5,606,720 字节。减少的约 1.20 MiB 主要来自省掉中间图，Python 路径也受益。这项指标只包含可被跟踪的分配，不代表整个进程的内存或显存。

限核测试只修改当前基准进程的亲和性，并将 OpenCV 限制为单线程。未调整系统频率或硬件功耗。测试未包括游戏、截图、模型推理、输入延迟和界面帧率，不能用它推算整机提速。

## 开发与验证

以下命令用于有 Windows x64 C++20 工具链和 CMake 的开发机。构建脚本会查找系统或 Visual Studio 自带的 CMake。

```powershell
uv sync --locked --group dev --group native
uv run --no-sync python scripts/build_remielle_core.py
$env:PYTHONPATH = 'src'
$env:REMIELLE_CORE = 'native'
uv run --no-sync python -c "from remielle_core.vision import self_check; print(self_check())"
uv run --no-sync pytest tests/remielle_core tests/one_dragon/yolo -q
uv run --no-sync python scripts/benchmark_remielle_core.py
uv run --no-sync python scripts/benchmark_remielle_core.py --two-cores
$env:REMIELLE_CORE = 'python'
uv run --no-sync pytest tests/remielle_core tests/one_dragon/yolo -q
Remove-Item Env:REMIELLE_CORE
```

默认 `auto`，设为 `python` 可对照兼容实现，`native` 要求原生扩展能加载，构建检查不会被静默回退掩盖。构建时先在临时目录加载并验证实际计算，再替换目标扩展。发行构建使用 `deploy/build_full.bat`。安装器和便携包共同包含新编译的扩展，随安装清单校验 SHA-256。冻结程序的 `--ui-smoke` 报告包含 `remielle_core.backend` 与 `remielle_core.status`。

## 下一步的取舍

下一批先测截帧到战斗动作的总耗时、队列中帧的年龄和丢弃数。现有 GDI 取帧已直接借用 DIB 缓冲，OpenCV 转色后需要独立的结果才能让下一次截图安全复用缓冲。只有实测拷贝或分配造成明显延迟，才考虑带所有权的帧池和有界队列。音频也要先对照连续采样的延迟和漏检率。业务调度、账号和记忆、Qt 展示继续留在 Python，避免引入两套状态。
