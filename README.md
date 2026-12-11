<div align="center">

<img src="assets/ui/remielle/app-icon.png" width="88" alt="蕾米埃尔小助手应用图标">

# 蕾米埃尔小助手

**把日常交给我，留些时间给喜欢的事。**

面向 Windows 的开源《绝区零》AI 游戏助手 · 原生对话 · 真实账号感知 · 日常自动化

![Windows](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D4?logo=windows)
![Version](https://img.shields.io/badge/Version-0.33.0-8B75BC)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/UI-PySide6%20%2B%20Fluent-8B75BC)
[![License](https://img.shields.io/badge/License-GPL--3.0-8B75BC)](LICENSE)

[下载安装](https://github.com/ManSui5201314Love/RemielleAssistant/releases/latest) · [界面预览](#界面预览) · [使用指南](docs/USER_GUIDE.md) · [后续计划](docs/ROADMAP.md) · [开发文档](docs/develop/README.md) · [参与与反馈](docs/COMMUNITY.md)

</div>

---

让蕾米埃尔陪你聊天、查看有来源的游戏档案，按你的授权调用任务工具；把需要重复处理的日常交给现有自动化流程。回答支持直接点选与计算，长期记忆可以查看、纠错和删除。

| 你可以做什么 | 当前交付状态 |
| --- | --- |
| 与蕾米埃尔流式对话、联网查资料、回答她的提问，经授权调用任务与计划工具 | **0.33.0 安装版**，见[对话指南](docs/USER_GUIDE.md#与蕾米埃尔对话) |
| 扫码绑定米游社，在首页查看账号、代理人、邦布与调频记录 | **0.33.0 安装版**；数据受接口与分页范围限制，见[账号服务说明](docs/develop/zzz/remielle_miyoushe.md) |
| 日常任务、定时计划、安装更新、桌宠与整个助手的托盘 | **0.33.0 安装版**，见[使用指南](docs/USER_GUIDE.md) |
| 在回答中点选方案、拖动计算器、查看图表，本地交互不额外调用模型 | **0.33.0 安装版**，见[生成式界面](docs/develop/zzz/remielle_generative_ui.md) |
| 跨会话保留称呼、偏好和明确约定，在「对话设置 → 长期记忆」管理 | **0.33.0 安装版**，见[长期记忆](docs/develop/zzz/remielle_memory.md) |

当前产品版本为 **0.33.0**；本版加入生成式交互界面与长期记忆，继续打磨调用效率、人设表达及真实游戏流程。验证范围见[人设实测报告](docs/develop/zzz/remielle_persona_validation_20261206.md)，下一步见[路线图](docs/ROADMAP.md#接下来的验收顺序)。

## 界面预览

0.33.0 之后的源码正在完善[每日账号摘要](docs/develop/zzz/remielle_daily_context.md)与 [Agent 查询收尾](docs/develop/zzz/remielle_agent_budget.md)。这些改进先随源码验证，安装版的具体能力以当前发行说明为准。

> **0.33.0 界面**：整套界面依据 [apple-design-skill](https://github.com/dickwu/apple-design-skill) 与 Apple HIG 重制，保留三月七小助手启发的任务排布，覆盖总览、任务、运行、计划、工具箱、设置、账号与对话。截图来自隔离配置下的原生 Qt 页面，账号、消息与计划均为演示数据；发行状态以正式下载页为准。

可交互 HTML 设计参考位于 [design/remielle](design/remielle/README.md)，克隆后用浏览器打开 `index.html`。原生页面在此基础上继续按实际反馈调整；最新的账号、角色与调频排布见 [本轮界面说明](docs/develop/zzz/remielle_ui_20261205.md)，继续复用现有配置和控制器。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-dark.png">
  <img src=".github/image/remielle-light.png" alt="蕾米埃尔小助手总览">
</picture>

账号昵称、等级、代理人图片与 S 级调频放在左侧，任务和定时计划放在右侧。浅色使用雾白与白色内容表面，深色使用石墨灰层次；原有 CG 背景与一只 Q 版人物保留蕾米埃尔的风格。
六套官方透明 GIF 保留，支持点击与键盘切换表情；系统关闭动画时显示静态表情。`Ctrl+Shift+B` 隐藏或恢复侧栏，`Ctrl+K` 打开入口搜索。配色、可访问交互与实测范围见 [Apple 设计说明](docs/develop/zzz/remielle_apple_design.md)。

| 任务设置 | 定时计划 |
| :---: | :---: |
| ![任务设置](.github/image/remielle-tasks.png) | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-schedule.png"><img src=".github/image/remielle-schedule-light.png" alt="定时计划"></picture> |
| 选任务后直接调整设置，窄窗口自动上下排列 | 时间卡片、搜索筛选与运行记录 |

<details>
<summary>查看运行页、工具箱、设置与安装器</summary>

![运行页](.github/image/remielle-run.png)

![工具箱](.github/image/remielle-tools.png)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-settings-dark.png">
  <img src=".github/image/remielle-settings-light.png" alt="分类设置与搜索">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-installer-dark.png">
  <img src=".github/image/remielle-installer-light.png" alt="蕾米埃尔小助手安装器">
</picture>

*安装器沿用自有安装与升级流程，具体版本以下载页为准。*

</details>

## 日常操作，放在顺手的位置

| 页面 | 可以做什么 |
| --- | --- |
| **总览** | 查看账号、今日进度与下次定时；连接米游社后显示真实电量、绳网档案、代理人和调频摘要；一键开始已启用的任务 |
| **蕾米埃尔** | DeepSeek 流式聊天、真实账号查询、联网来源、选项提问、可点选讲解图；按你的授权调用任务与定时计划 |
| **任务** | 搜索与筛选任务，调整顺序、启用状态，在右侧编辑原有设置 |
| **运行** | 开始、暂停、继续和停止；查看实时日志；展开运行范围与结束后操作 |
| **定时计划** | 搜索与筛选计划，新建、编辑、复制、停用和删除；管理等待队列与冲突处理 |
| **工具箱** | 打开游戏辅助、体力计划、预设编队、资源与账号管理 |
| **设置** | 按游戏、环境、通知、外观四类查找选项，支持当前分类内搜索，修改自动保存 |
| **账号与米游社** | 扫码绑定对应角色，查看便笺、代理人、邦布与六频道调频记录，和总览、聊天共用数据 |

每日任务、每周任务、战斗与空洞辅助等能力继续使用现有应用系统。各账号的任务配置与运行记录保持独立。

任务列表支持整行进入设置，详情区收紧头部，工具箱按图标卡片排列；「关于与鸣谢」集中放置帮助与署名。
任务与定时状态在原有条目上更新，保留选择、滚动位置和操作焦点。
战斗识别限制同类未完成任务的数量，减少慢识别时的历史帧排队；连招与按键时序沿用原配置。

## 开始使用

需要 **Windows 10 / 11 64 位**。识别采用 **1920 × 1080** 标准坐标，支持常规 16:9 游戏窗口的缩放；尚未适配浏览器云游戏。

### 桌面陪伴与更新

把首页蕾米埃尔拖到窗口外，或在工具箱点击「请蕾米埃尔到桌面」，即可打开桌宠。右键切换动作、大小、置顶、漫步、暂停及下次恢复；关闭桌宠后不会自动再出现。原有六张 GIF 和 CG 保留。

桌宠右键「和蕾米埃尔聊聊」打开独立对话小窗，与主窗口共享当前账号、历史和模型设置。主窗口最小化后收进整个小助手的托盘图标，桌宠、聊天和定时任务继续运行；单击或双击托盘图标恢复，右键菜单提供对话、显示桌宠和退出。关闭按钮仍退出程序；关闭对话小窗只收起视图。

| 桌宠对话小窗 | 整个小助手的托盘菜单 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-pet-chat-dark.png"><img src=".github/image/remielle-pet-chat-light.png" alt="与主窗口共享会话的桌宠对话"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-tray-dark.png"><img src=".github/image/remielle-tray-light.png" alt="蕾米埃尔小助手托盘菜单"></picture> |

主窗口和桌宠继续共用唯一控制器；工具授权、模型和联网选择同步生效。

每次启动异步检查本仓 GitHub 正式版；工具箱也可手动检查或离线阅读更新信。安装版下载更新后校验大小与 SHA-256，安装前再次校验，任务与资源下载空闲后由独立安装器接手。源码运行请到发行页另行安装。

### 下载安装版

前往 [正式版下载页](https://github.com/ManSui5201314Love/RemielleAssistant/releases/latest)，选择：

| 文件 | 用途 |
| --- | --- |
| **RemielleAssistant-Setup-0.33.0.exe** | 自有安装向导，选择目录后校验并安装；包含 Python 运行环境 |
| **RemielleAssistant-0.33.0-Windows-x64.zip** | 便携版，完整解压后运行 `RemielleAssistant.exe` |
| **SHA256SUMS.txt** | 核对下载文件的 SHA-256 |
| **verify_release.ps1** | 对照本仓 Release 资产验证文件大小、SHA-256 和可用的签名信息，不启动文件 |

安装向导提供「开机自启动」与「桌面快捷方式」复选框；自启动默认关闭，升级保留此前选择。

安装到独立空目录；使用本安装器的旧目录可以直接升级。个人配置、识别模型、已有本地应用和自定义文件会保留；失败时恢复原安装。
程序不再在启动时隐式克隆源码。识别模型按功能需要下载，模型、OCR 和环境资源继续使用兼容的原下载源。

0.30.2 统一界面、定时计划和后端的任务运行权：准备与收尾期间保持占用，人工停止后等待实际退出；提交竞争保留排队顺序，执行中的计划不会重复堆积，结果保存失败只重试记录。详见 [调度生命周期](docs/develop/one_dragon/scheduling_lifecycle.md)。

0.30.0 增加任务准备检查与本地运行报告：缺少配置会显示具体原因和处理入口，执行失败与恢复失败会向上汇总，避免误报完成。设置加载失败可重试，已移除插件市场与壁纸模式，保留原有深浅主题、六套角色动画和 CG。

原作者遥测已关闭；模型与 OCR 资源下载加入 SHA-256、大小和解压检查，兼容原有下载源。主仓提供离线测试与 Windows CI。已同步的 3.4 角色与战斗配置优化继续保留。

安装包目前没有代码签名证书。下载后请使用 `verify_release.ps1` 或 SHA-256 清单核对；校验结果会明确区分文件完整性与签名状态。

### 与蕾米埃尔对话

侧栏「蕾米埃尔」或桌宠菜单「和蕾米埃尔聊聊」打开对话。在 **API 连接** 保存 DeepSeek 密钥后，输入栏可以直接选 **V4 / V4 Pro**、结使化程度和联网。**对话设置** 单独管理「自动同意工具调用」，默认关闭；开启后允许直接启动、控制任务和增删定时计划，提问仍由你回答。

> **0.33.0 对话界面**：可搜索的历史侧栏、流式正文、可展开的工具过程与底部输入区。截图使用隔离配置，不包含私人聊天；本版新增的交互组件和长期记忆入口见下方。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-chat-redesign-dark.png">
  <img src=".github/image/remielle-chat-redesign-light.png" alt="0.33.0 对话与可点选讲解图，隔离配置预览">
</picture>

| 结使化程度 | 适合怎样的交流 |
| --- | --- |
| 从容应答 | 日常问题，轻快回应 |
| 微光共鸣 | 多想一步，再告诉你 |
| 羽翼展开（默认） | 梳理线索，认真推敲 |
| 结使化 | 深入分析，解开难题 |

这些名称是本助手的界面表达。聊天需要联网，API 用量按自己的 DeepSeek 账户计费；启动和切换页面不会调用模型。密钥与协议续接数据使用当前 Windows 用户加密，普通对话记录按账号保存在本机。实际操作按你的授权设置进入现有调度器，任务结果以程序返回为准。首页电量来自米游社，缺失显示未知；聊天可查询明确标记为估算的本地电量，以及米游社便笺、代理人、邦布与调频摘要，并说明来源、查询时间和数据范围。

讲队伍搭配或任务衔接时，回答可附带彩色讲解图，点选队员或步骤切换说明，图示随会话保存。图示只是讲解，不证明角色拥有情况、最优配队或任务完成，也不会因点击而运行游戏。设计参考 [ChatGPT Intelligent UI](https://help.openai.com/en/articles/20001598-intelligent-ui-in-chatgpt)，由本项目原生 Qt 组件呈现。

<details>
<summary>后续源码优化：桌宠历史、状态恢复与任务跳过</summary>

窄窗打开历史时，先完整显示会话列表，选好后回到聊天；生成期间仍能返回。宽窗口继续并排显示。设置草稿、错误提示和历史阅读位置在刷新时保留，窗口销毁后的迟到回调也已修复。

| 浅色历史页 | 深色历史页 |
| :---: | :---: |
| ![浅色桌宠历史](.github/image/remielle-chat-history-light.png) | ![深色桌宠历史](.github/image/remielle-chat-history-dark.png) |

开始前会列出任务缺项，可以前往配置、跳过未配置任务继续，或取消运行。缺项跳过与真实执行失败分别记录，运行结束后保留具体原因。

| 浅色运行前检查 | 深色运行前检查 |
| :---: | :---: |
| ![浅色运行前检查，隔离演示](.github/image/remielle-preflight-light.png) | ![深色运行前检查，隔离演示](.github/image/remielle-preflight-dark.png) |

截图使用隔离的演示会话与配置缺项。**这部分随 0.33.0 交付。** 实现与验证见 [对话状态优化](docs/develop/zzz/remielle_chat_state_20261205.md)。

任务日志与跳过规则见[运行前检查与配置缺项跳过](docs/develop/zzz/remielle_run_preparation_20261205.md)。

</details>

| 对话设置 | API 连接 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-chat-preferences-dark.png"><img src=".github/image/remielle-chat-preferences-light.png" alt="独立的自动同意工具调用设置"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-chat-api-dark.png"><img src=".github/image/remielle-chat-api-light.png" alt="独立的 DeepSeek 密钥连接设置"></picture> |

使用与数据说明见 [对话指南](docs/USER_GUIDE.md#与蕾米埃尔对话)；角色书来源与边界见 [AI 模块设计](docs/develop/zzz/remielle_ai.md)。

### 能直接点选、计算的回答（开发源码）

聊配队时切换分工色块，算资源时直接拖动数字，做计划时勾选清单。现在的源码已接入原生生成式交互界面：切换卡片、五种图表、计算器、表单、清单、流程图、时间轴、对比和看板，按模型生成顺序穿插在正文中。普通闲聊仍然自然回答，不强行堆组件。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-generative-chat-dark.png">
  <img src=".github/image/remielle-generative-chat-light.png" alt="原生聊天中的语义色块与正文混排，隔离演示">
</picture>

| 桌宠也能直接交互 | 图表保留来源与未知值 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-generative-pet-dark.png"><img src=".github/image/remielle-generative-pet-light.png" alt="桌宠与主窗口共享交互状态，隔离演示"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-generative-chart-dark.png"><img src=".github/image/remielle-generative-chart-light.png" alt="原生多系列图表，明确标记为示例，未知值不按零计算"></picture> |

色块按内容语义使用柔和配色，选中后增强强调，深浅色分别适配。点击、输入和计算只更新本地组件，不重新请求模型、不刷新整段回答、不推走阅读位置，也不启动游戏。主窗口、桌宠和重启后的历史共用已保存状态；提交过的表单不会再次执行。

真实账号图表引用本轮米游社或本地工具快照，示例数据另行标识。两款模型的四档结使化、九类组件和真实便笺看板已做实际调用；后续实测补通 Flash 的搜索、原文读取、来源引用到原生切换组件链路，Pro 的较长网页场景仍有工具循环上限待改善。

**这部分随 0.33.0 交付。** [协议、组件开发与验证边界](docs/develop/zzz/remielle_generative_ui.md)记录实际结果，截图均为隔离演示，不包含真实账号或私人聊天。

> **0.33.0 对话能力**：流式对话、选项提问、精确查询、联网搜索、网页读取、生成式交互和历史状态恢复一起交付。使用入口、检索计费和取消行为见 [对话指南](docs/USER_GUIDE.md#与蕾米埃尔对话)。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-ai-tools-dark.png">
  <img src=".github/image/remielle-ai-tools-light.png" alt="开发源码中的选项提问与检索来源，离线交互演示">
</picture>

*工具问答流程示例（前一轮源码截图）：用户提交回答后继续当前轮，运行任务或保存计划仍需单独确认。*

### 会记得你的偏好（开发源码）

「对话设置 → 长期记忆」可以查看、搜索、修改、删除、清空或关闭记忆。默认自动保存有依据的称呼、稳定偏好与明确约定；正文直接摘录用户原话，保留来源与更新时间。新会话、重启和切换模型后继续使用同一账号的记忆，主窗口和桌宠共享；关闭后停止检索和自动保存。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-memory-dark.png">
  <img src=".github/image/remielle-memory-light.png" alt="原生长期记忆管理，隔离示例">
</picture>

记忆按账号使用 Windows 加密保存。密码与凭据不写入记忆，删除会话和清理长期记忆分别操作；删除本地账号会清理其聊天和记忆，防止编号复用继承旧数据。普通编辑与检索不调用模型，模型使用记忆工具时仍按现有对话续接计费。

已做真实日常聊天、跨会话、纠正、遗忘、重启与模型切换测试，并根据实际回复修正过度揣测、劝睡和记忆缺口表达。[实现与使用边界](docs/develop/zzz/remielle_memory.md)、[人设实测与仍需观察的问题](docs/develop/zzz/remielle_persona_validation_20261206.md)保留失败与复测结论。长期记忆随 0.33.0 交付。

### 米游社扫码与便笺

在总览「我的绳网档案」连接米游社，也可通过对话页头或「账号与米游社」进入，用手机扫码并确认。单个角色自动选中，多个角色由你选择。首页与账号入口使用游戏昵称；详情可切换代理人、邦布及六个调频频道。S 级优先展示大图、名称、类型、日期和两次 S 级之间的抽数，兼顾代理人、音擎和邦布；全部逐抽记录可展开。每频道每轮最多五页，缺少前一次 S 级时显示抽数未知，不据此推断完整历史或当前保底。主窗口、桌宠和对话工具共用绑定与缓存。

凭据由 Windows 当前用户加密保存在本机，重启后保留；不会提交到仓库。账号切换、取消和退出会使在途扫码失效；只有退出本机登录或删除对应本地账号时才清理绑定。便笺是米游社接口快照，不能作为自动任务已完成的证明。具体行为见 [扫码使用说明](docs/USER_GUIDE.md#米游社扫码与游戏档案)。这项能力已在 0.33.0 交付。

<details>
<summary>查看深浅色游戏档案、调频与扫码流程</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-miyoushe-records-dark.png">
  <img src=".github/image/remielle-miyoushe-records-light.png" alt="米游社游戏档案与代理人列表，演示数据" width="680">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-miyoushe-gacha-dark.png">
  <img src=".github/image/remielle-miyoushe-gacha-light.png" alt="常驻频道 S 级代理人与音擎大图、抽数及日期，演示数据" width="680">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-miyoushe-dark.png">
  <img src=".github/image/remielle-miyoushe-light.png" alt="米游社扫码界面，二维码为离线演示值，请勿扫码" width="570">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-miyoushe-notes-dark.png">
  <img src=".github/image/remielle-miyoushe-notes-light.png" alt="已绑定角色与便笺界面，角色和数值均为离线演示数据" width="570">
</picture>

*档案与调频图来自当前原生 Qt 页面：演示账号和数值，公开游戏图片；不包含测试账号信息。扫码与便笺两图保留前一轮流程截图，二维码为离线演示值，不能用于登录。代理人与邦布图片来自米游社，音擎图片目录见 [素材来源](THIRD_PARTY_NOTICES.md#public-w-engine-image-directory)。*

</details>

### 从源码运行

开发者需另行准备 **Python 3.11 与 uv**。

### 1. 获取源码

```powershell
git clone https://github.com/ManSui5201314Love/RemielleAssistant.git
cd RemielleAssistant
```

### 2. 启动助手

双击根目录的 **`start.bat`**。它会申请管理员权限、检查虚拟环境并在缺少依赖时运行 `uv sync`，启动失败会保留报错。

也可以在已准备好依赖的终端运行：

```powershell
uv sync
$env:PYTHONPATH = 'src'
.venv\Scripts\python.exe src\zzz_od\gui\app.py
```

### 3. 配置与运行

1. 在「设置」中配置游戏路径、区服和控制方式，并检查模型资源。
2. 在「任务」中启用需要的功能，按需调整体力、编队等设置。
3. 回到「总览」开始任务，或在「定时计划」添加执行时间。

完整操作见 [使用指南](docs/USER_GUIDE.md)。开发环境与测试说明见 [开发文档](docs/develop/README.md)。

## 定时计划

计划保存在 `config/schedule.yml`，重启后继续保留；示例见 [schedule.sample.yml](config/schedule.sample.yml)。

- **周期**：每天、指定星期，或未来某一天的一次性计划。
- **目标**：选择账号，执行整套已启用任务或某个可独立运行的应用。
- **冲突**：默认排队，也可以设为忙碌时跳过；共享同一运行入口，避免多个任务争用游戏窗口。
- **控制**：可立即运行、取消排队、暂停与停止，编辑时保留最新执行记录。
- **管理**：按名称、账号或目标搜索，按启用状态筛选；复制与删除位于卡片的「更多操作」菜单。
- **时间**：以运行电脑的本地时间为准，程序需保持开启；关闭、休眠或错过的时段不补跑。

运行队列与持久化规则见 [调度说明](docs/develop/one_dragon/schedule.md)。

## 外观与素材

- **深浅主题**：浅色使用彩色 CG，深色使用灰白 CG；正文叠加渐变与半透明卡片，页面与控件同步切换。
- **看板娘**：保留原来的六套官方透明 GIF；连点三次轮换表情，每次点击都有弹跳反馈。
- **欢迎区**：一张连续 CG 配合原有 Q 版形象；主窗口使用随深浅主题切换的官方 CG 背景。
- **应用图标**：参考官方蕾米埃尔形象生成粉发、羽饰与紫色缎带图标，用于窗口、启动器与安装器。
- **产品版本**：当前为 `0.33.0`，名称旁直接显示；启动器与源码诊断信息可悬停查看、点击复制。

发行安装器由本项目独立实现，提供路径选择、深浅主题、文件校验、取消、升级保留配置与失败回退；不调用旧安装器。

角色名称与形象权利归米哈游所有。素材的来源、作者署名和使用说明见 [素材说明](assets/ui/remielle/README.md)；图片素材不因收录进仓库而自动适用代码许可证。

## 开发与致谢

当前产品版本为 **0.33.0**，合入整套界面、米游社图文档案、流式对话、联网与提问，并加入独立设置、自动同意和可点选讲解图，可下载状态以 [正式发行页](https://github.com/ManSui5201314Love/RemielleAssistant/releases/latest) 为准。已完成的有限真实服务测试和未验收范围见 [实测记录](docs/develop/zzz/remielle_ai_live_validation.md)，离线回归不代表真实游戏全流程通过。后续工作见 [后续计划](docs/ROADMAP.md)，版本与更新兼容见 [版本规范](docs/VERSIONING.md)。

蕾米埃尔的界面与安装体验在本仓库继续开发，界面排布参考 [March7thAssistant](https://github.com/moesnow/March7thAssistant)。自动化框架与依赖的来源见 [开源致谢](docs/ACKNOWLEDGEMENTS.md)，感谢原作者与所有贡献者。

图像识别、自动战斗、寻路与游戏操作沿用原有实现；桌面界面重新组织，并接入可持久保存的调度与共享运行状态。现有模块名、配置键及接口继续保留，方便兼容已有配置。

代码遵循仓库中的 [GPL-3.0 许可证](LICENSE)。本项目仅供学习交流，请勿用于商业代练或售卖。
