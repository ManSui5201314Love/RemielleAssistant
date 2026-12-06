# 参与与反馈

蕾米埃尔小助手正在从自动化工具发展为具有角色人格、真实账号感知和交互式回答的 AI 游戏助手。新用户先看 [使用指南](USER_GUIDE.md)，开发者先看 [开发入口](develop/README.md)；正在做什么、怎样才算完成，以 [路线图](ROADMAP.md) 为准。

## 报告问题或提出改进

- [报告 Bug](https://github.com/ManSui5201314Love/RemielleAssistant/issues/new?template=bug_report.yml)：说明版本或提交、启动方式、出现问题的模块、复现步骤、期望和实际结果。AI 问题补充模型、结使化、联网与自动同意状态；游戏问题补充游戏版本、分辨率和任务配置。
- [提出改进](https://github.com/ManSui5201314Love/RemielleAssistant/issues/new?template=feature_request.yml)：从真实场景说明哪里不顺手、希望怎样操作。界面问题附深浅主题或窗口尺寸，功能建议先对照路线图。
- 截图和日志先脱敏。不要上传 API Key、Cookie、扫码凭据、完整私人聊天，也不要打包 `config/ai/` 或 `config/miyoushe/`。缺少日志也可以先说明现象和时间，后续再补充。

本仓已有 Issues；截至 **2026-12-06** 本轮核实时，Discussions 尚未开启，先使用以上入口，不放置无法使用的讨论链接。

## 参与开发

从能复现的问题开始：运行主仓离线测试，按调用链找到最小修复范围，再附验证结果提交 PR。主仓测试、环境和约束见 [开发指南](develop/README.md) 与 [AGENTS.md](../AGENTS.md)。对话、记忆和生成式界面的说明分别见 [AI 模块](develop/zzz/remielle_ai.md)、[长期记忆](develop/zzz/remielle_memory.md) 与 [组件开发](develop/zzz/remielle_generative_ui.md)。

保留旧配置和历史兼容，提交前检查敏感文件；模型调用与真实游戏验证注明实际条件和未完成范围。第三方代码与角色素材保留出处，图片授权与 GPL 代码许可分别说明。

## 仓库展示准备

以下是本轮整理的建议，**不是已经应用的 GitHub 设置**。本轮核实时，About 仍使用上游改造介绍，Topics 为空；后续配置时再核对实际状态。

建议 About：

> 蕾米埃尔小助手：面向 Windows 的开源绝区零 AI 游戏助手，集成角色对话、米游社账号感知与日常自动化；开发源码支持生成式交互界面和可管理的长期记忆。

建议 Topics：

```text
zenless-zone-zero zzz ai-agent deepseek generative-ui long-term-memory
desktop-pet game-assistant automation python pyside6 windows
```

这些标签对应当前项目内容。GitHub 支持通过相关 Topics 帮助用户发现仓库，添加方式见 [GitHub 官方说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/classifying-your-repository-with-topics)。Discussions、社交预览图和独立网站可以按后续维护需要配置，不把未上线服务写成已有入口。

## 一次实际演示的内容

适合先展示真实使用，再介绍技术；以下是录制清单，不代表已经完成录制或对外发布。

| 片段 | 要展示的行为 | 画面需要说明什么 |
| --- | --- | --- |
| 首页与账号 | 查看昵称、代理人、邦布和调频图文记录 | 隐去 UID 等私人信息；演示数据与真实数据区分，接口范围不说成完整游戏历史 |
| 原生对话 | 连续聊天、流式输出、切换模型与结使化 | 标明使用的模型、版本；使用自己的 API 账户，不展示密钥 |
| 查询与工具 | 从只读资料到具体操作确认，再查看返回结果 | 已受理、完成、失败分别说明；不能用角色台词代替真实任务结果 |
| 生成式回答 | 点选方案、拖动计算器、切换主题与窄窗口 | 标注开发源码；说明普通组件交互是本地更新，没有额外模型调用 |
| 记忆连续性 | 记住明确偏好，新会话查询，再纠错、删除 | 使用临时演示账号；同时展示管理入口与删除结果，标注开发源码 |
| 自动化与恢复 | 常用任务、定时冲突、停止或缺项跳过 | 只展示实际录到的结果；记录游戏版本和源码提交，保留失败反馈 |

可以先发布开发记录，积累复现与反馈，再在下一功能版通过安装升级和实机验收后集中展示。README 已有原生深浅色截图；不要把概念图当实机，把源码候选当作当前安装包能力，或用文件差异率和主观完成百分比证明技术独立。

源码许可与素材来源分别见 [LICENSE](../LICENSE)、[开源致谢](ACKNOWLEDGEMENTS.md) 与 [第三方说明](../THIRD_PARTY_NOTICES.md)。本项目是第三方开源项目，展示时保留实际依赖和来源，不暗示官方合作或作未经验证的保证。
