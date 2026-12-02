# 仓库与资源来源

[开发入口](../README.md) · [环境搭建](quickstart.md) · [发行构建](../zzz/remielle_release.md)

| 内容 | 位置 | 维护边界 |
| --- | --- | --- |
| 产品源码与文档 | [RemielleAssistant](https://github.com/ManSui5201314Love/RemielleAssistant) | GUI、任务、设置、调度、自有安装器 |
| Windows 发行包 | [Releases](https://github.com/ManSui5201314Love/RemielleAssistant/releases) | 安装版、便携版与校验文件 |
| 反馈与贡献 | [Issues](https://github.com/ManSui5201314Love/RemielleAssistant/issues) | 复现步骤、日志与改进建议 |
| 测试与截图数据 | [兼容测试资源](https://github.com/OneDragon-Anything/zzz-od-test) | 克隆至主仓 `zzz-od-test/`，不随产品包分发 |
| 识别与环境资源 | `config/repository.yml` | 模型、OCR、Python 环境和镜像保留原地址 |

测试仓独立管理，主仓 `.gitignore` 忽略 `zzz-od-test/`。执行测试时显式指定目录；测试修改在测试仓内提交。本次产品回归补丁也附在 Release 中，便于重建验证环境。

产品帮助与公告由本仓的 `docs/USER_GUIDE.md` 和 `config/notice.json` 维护。模型训练、资源发布与插件市场沿用原资源协议，避免换链接后无法启动。本仓不声明原项目的代码镜像、网站和发布流水线属于自己。
