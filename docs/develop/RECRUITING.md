# 参与蕾米埃尔小助手开发

欢迎改进界面、完善文档、补充测试和维护绝区零自动化功能。
请先确认当前代码与配置的实际行为，保留已有账号数据、任务记录及插件兼容性。

## 从哪里开始

| 方向 | 建议入口 |
| --- | --- |
| 界面与交互 | [界面结构](zzz/remielle_ui.md)、`src/zzz_od/gui/` |
| 应用与插件 | [应用开发指南](guides/application_plugin_guide.md) |
| 设置与配置 | [应用设置指南](guides/application_setting_guide.md) |
| 调度与状态 | [定时计划](one_dragon/schedule.md) |
| 测试与回归 | [测试说明](testing/README.md) |

## 提交前

1. 按 [快速开始](setup/quickstart.md) 准备 Python 3.11、uv 与依赖。
2. 阅读 [项目协作规范](../../AGENTS.md) 与相关模块文档。
3. 控制改动范围，说明用户能观察到的变化与旧配置兼容方式。
4. 运行与改动相符的测试；界面改动附深浅主题截图，说明未验证的部分。
5. 在 [当前仓库](https://github.com/ManSui5201314Love/RemielleAssistant) 提交 Issue 或 Pull Request。

基础自动化来自上游项目及其贡献者。与上游通用能力有关的修复，请保留来源说明，并按双方仓库的协作流程提交。
