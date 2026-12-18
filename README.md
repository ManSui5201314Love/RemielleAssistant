<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-cover-dark.svg">
  <img src=".github/image/readme-cover-light.svg" alt="蕾米埃尔小助手：把日常交给我，留些时间给喜欢的事。" width="1440">
</picture>

<div align="center">

<img src="assets/ui/remielle/official/01.gif" width="112" alt="原版蕾米埃尔动态表情">

# 蕾米埃尔小助手

**你的绝区零日常，也可以有一位共犯。**

原生 Windows 助手，将日常自动化、米游社档案、AI 对话和桌宠放在一起。

![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%2F%2011-7052A3)
![开发源码 0.9.0](https://img.shields.io/badge/Remielle_Core-0.9.0-65589C)
![当前安装版 0.33.0](https://img.shields.io/badge/安装版-0.33.0-7052A3)
[![离线回归](https://github.com/ManSui5201314Love/RemielleAssistant/actions/workflows/offline-tests.yml/badge.svg)](https://github.com/ManSui5201314Love/RemielleAssistant/actions/workflows/offline-tests.yml)
[![GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-626267)](LICENSE)

### [下载 Windows 安装版](https://github.com/ManSui5201314Love/RemielleAssistant/releases/latest)

安装包自带运行环境，也可下载便携版，完整解压后运行。

**Android 测试版** · 国服官服 · Shizuku 免 Root

先选「仅预览国服」检查手机兼容性，再试「进入街区」或「打开快捷手册」。手机实测待完成，暂未移植日常和战斗。[安装与构建说明](android/README.md)

<sub>下图展示 0.9.0 开发源码。当前 0.33.0 公开安装包不含本轮新功能。</sub>

</div>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-overview-dark.png">
  <img src=".github/image/readme-overview-light.png" alt="当前源码的总览页：账号档案、今日任务、定时计划与蕾米埃尔" width="1440">
</picture>

<p align="center"><sub>原生 Qt 界面，支持浅色、深色和跟随系统。本文截图使用隔离演示配置，账号、聊天、任务与调频数据均为演示，不代表实际游戏执行结果。</sub></p>

打开总览，先看账号、电量和今天还差几项。点「全部档案」看代理人，点「调频记录」直接打开最近一次 S 级所在的频道。右侧点「只看未完成」，就能从清单进入对应任务。第一次打开还没设置游戏路径，可以从「运行前检查」直接前往配置。

## 让她接手重复的日常

刮刮卡、咖啡店、录像店营业、奖励领取、体力计划，以及每周任务、式舆防卫战等自动化入口，集中在任务页。选择项目、调整设置，再开始运行；每个账号保留自己的配置与记录。

| 选好任务，直接配置 | 到了时间，按计划执行 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-tasks-dark.png"><img src=".github/image/readme-tasks-light.png" alt="当前任务页：任务列表、启用状态与内嵌设置"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-schedule-dark.png"><img src=".github/image/readme-schedule-light.png" alt="当前定时计划页：每日、每周和一次性计划"></picture> |
| 按「已启用」「待配置」「运行失败」筛选，窄窗口直接下拉选任务 | 按时间查看下一次执行，也能只看「当前账号」或「需要处理」的计划 |

定时任务与手动运行共用执行入口。忙碌时可排队或跳过；人工停止后等待真正退出，再处理下一项。程序需要保持开启，电脑休眠或关闭后不会补跑错过的时段。

## 想她了，也能随时来找她

蕾米埃尔以流式方式回答，支持 DeepSeek、联网搜索、网页阅读和工具查询。她可以查看当前账号的任务状态、游戏档案与定时计划；需要补充条件时，会给出可选择的问题。

模型、结使化程度和联网开关就在输入框下方。自动同意放在「对话设置」，密钥放在「API 连接」。默认由你确认任务执行和计划变更。

### 「蕾米埃尔，帮我跑一下日常。」

**你来定，什么算日常。** 说一句“以后我的日常就是开录像店、喝咖啡，再领活跃度奖励”。她会按当前账号的约定列清单。今天想多刷两次丁尼，或者不想喝咖啡，直接告诉她就行。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-task-plan-dark.png"><img width="880" src=".github/image/readme-task-plan-light.png" alt="在聊天里调整任务顺序、选择丁尼副本和次数，缺少识别模型时可以跳过该项"></picture>
</p>

主对话和桌宠同步显示同一份清单。你可以勾选、加任务、挪顺序、改副本和次数。编辑不消耗模型额度，只有点开始才交给调度器。就算打开自动同意，最后这一步也留给你。

有些任务没配好，她会先列出来。确认跳过后，其他任务继续跑，进度和结果就在原消息里更新。比如下图，四项日常做完三项，体力计划缺了副本和次数，结果就是「部分完成」。

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-chat-receipt-dark.png"><img width="59%" src=".github/image/readme-chat-receipt-light.png" alt="在主对话展开每日任务，跳过的体力刷本可直接去配置或单项重试"></picture>
  <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-pet-receipt-dark.png"><img width="37%" src=".github/image/readme-pet-receipt-light.png" alt="桌宠小窗同步同一条任务的摘要，显示需要补充的配置"></picture>
</p>

在主窗口或桌宠里点 **最近任务 → 展开明细 → 只看待处理**。缺副本或次数时，点 **去配置**，补好后点 **返回原处**。再点 **重试这一项**，只补跑选中的任务。原记录保留，重试结果单独更新。点这些按钮不需要 API 密钥，也不消耗模型额度。

也可以直接问她 **「刚才为什么没跑完？」**，再说 **「我配好了，只重试体力刷本。」** 她会重新检查当前配置，按你的授权设置执行。若想查聊天外启动的任务，可以问「本机上一次运行有哪些没做完？」

停止生成只结束本轮回答。要停下已经提交的任务，请去「运行」页。

## 回答，可以直接动手试

讲配队时点选不同分工，算资源时调整数字，做计划时勾选步骤。切换卡片、图表、计算器、清单、表单和流程图直接穿插在正文里。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-generative-chat-dark.png">
  <img src=".github/image/remielle-generative-chat-light.png" alt="原生交互回答：柔和色块与正文自然融合，点选切换队伍分工" width="1160">
</picture>

| 桌宠小窗，也能点选 | 图表与计算，留在回答里 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-generative-pet-dark.png"><img src=".github/image/remielle-generative-pet-light.png" alt="桌宠对话中的交互回答"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-generative-chart-dark.png"><img src=".github/image/remielle-generative-chart-light.png" alt="原生图表与明确标注的演示数据"></picture> |

色块根据内容语义分配柔和配色，选中后加强强调。点选和计算只更新局部内容，不重新请求模型、不刷新整段回答、不改变阅读位置。历史与本地交互状态可以保存，重启后仍可继续查看。

## 账号里的角色与调频，图文一起看

手机米游社扫码确认后，查看电量、绳网档案、代理人、邦布和调频记录。首页、账号详情、主窗口对话和桌宠共用绑定及缓存，不必反复登录。

| 游戏档案与代理人 | S 级调频记录 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-miyoushe-records-dark.png"><img src=".github/image/remielle-miyoushe-records-light.png" alt="游戏档案及代理人图片，隔离演示账号"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-miyoushe-gacha-dark.png"><img src=".github/image/remielle-miyoushe-gacha-light.png" alt="代理人与音擎的 S 级大图、日期和抽数，隔离演示数据"></picture> |

S 级优先展示大图、名称、类型、日期，以及两次 S 级之间的抽数。代理人、音擎和邦布分别识别，全部逐抽记录可展开。接口只返回部分历史时，会标明范围；缺少前一次 S 级便显示抽数未知，不推测当前保底。

## 记得你的偏好，也让你随时改正

称呼、稳定偏好和明确约定可以跨会话保留。新会话、重启、换模型，仍使用当前账号的记忆；在「对话设置 → 长期记忆」中查看、搜索、修改、删除、清空或关闭。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-memory-dark.png">
  <img src=".github/image/remielle-memory-light.png" alt="长期记忆管理：查看、纠错、删除与关闭，截图内容为演示" width="640">
</picture>

记忆来自有依据的用户原话，不把模型补充的身份或经历当成事实。密码和凭据不写入记忆。密钥、米游社凭据及长期记忆按当前 Windows 用户加密保存在本机，不提交到仓库。

## 把蕾米埃尔，请到桌面

把首页的原版 GIF 拖到窗口外，或从工具箱打开桌宠。右键可以换动作、调大小、置顶、漫步或暂停，还能直接打开对话。六套官方透明 GIF 保留原文件。

| 桌宠对话 | 整个助手的托盘 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-pet-chat-dark.png"><img src=".github/image/remielle-pet-chat-light.png" alt="与主窗口共享会话的桌宠对话小窗"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/remielle-tray-dark.png"><img src=".github/image/remielle-tray-light.png" alt="蕾米埃尔小助手的托盘菜单"></picture> |

主窗口最小化后收进整个助手的托盘图标，对话、桌宠与定时任务继续运行。关闭对话小窗只收起视图；退出程序请使用主窗口关闭按钮或托盘退出。

## 找设置、换账号、看进度

| 设置 | 账号与米游社 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-settings-dark.png"><img src=".github/image/readme-settings-light.png" alt="搜分辨率后自动展开启动参数，并标出窗口尺寸"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-accounts-dark.png"><img src=".github/image/readme-accounts-light.png" alt="本地账号、游戏路径和区服设置"></picture> |
| 按 **Ctrl + F** 搜「分辨率」，回车直接定位到「窗口尺寸」 | 用备注区分本地账号，绑定米游社后显示游戏昵称 |

| 工具箱 | 运行 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-tools-dark.png"><img src=".github/image/readme-tools-light.png" alt="按用途排列的工具、桌宠和画中画开关"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-run-dark.png"><img src=".github/image/readme-run-light.png" alt="运行页按当前账号列出已完成与待处理任务，选中体力副本后展示原因和对应报告"></picture> |
| 搜「配队」找预设编队，搜「刷本」找体力计划，也能把蕾米埃尔拖到桌面 | 运行时跟随当前任务。结束后点 **待处理**，选中任务看原因，点 **查看本项报告** 直接定位到当次记录 |

## 结果说清楚，缺项有地方处理

开始前列出具体缺项。可以选中一项前往配置，也能跳过未配置任务继续其余流程。配置问题与真正执行失败分别记录；报告按任务显示原因，避免把“已跳过”写成“已完成”。

| 选中缺项，再去处理 | 查看逐项结果，再决定重试 |
| :---: | :---: |
| <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-preflight-dark.png"><img src=".github/image/readme-preflight-light.png" alt="最新源码的可选择缺项窗口，隔离测试数据"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset=".github/image/readme-report-dark.png"><img src=".github/image/readme-report-light.png" alt="最新源码的运行报告与逐项重试，隔离测试数据"></picture> |

缺项和报告使用独立窗口，关闭后保留原任务位置。跨页配置可以返回原处；重试前重新核验账号、配置、完成记录与运行状态，只处理明确选中的任务。

**版本说明**　上面的四页新版界面、报告操作、页面位置保留、每日账号摘要和识别性能改进已进入主分支。体验这些功能请运行源码，当前正式安装包仍为 0.33.0。

## 下载后，三步开始

1. **下载安装。** 打开下面的正式发行页，下载 Windows 安装包，选择独立目录。安装器提供开机自启动和桌面快捷方式选项；也可选择便携 ZIP，完整解压后运行 `RemielleAssistant.exe`。
2. **配置游戏。** 启动助手，设置当前账号的游戏路径、区服及控制方式，按需要下载识别资源。遇到缺项，按窗口提示处理。
3. **选择任务。** 启用需要的项目，调整体力、编队和战斗设置，再开始运行或创建定时计划。扫码米游社与 AI 对话均可按需要单独配置。

<p align="center"><strong><a href="https://github.com/ManSui5201314Love/RemielleAssistant/releases/latest">下载蕾米埃尔小助手 · Windows x64</a></strong></p>

| 下载文件 | 用途 |
| --- | --- |
| `RemielleAssistant-Setup-0.33.0.exe` | 安装版，自带 Python 运行环境，支持升级保留配置及失败回退 |
| `RemielleAssistant-0.33.0-Windows-x64.zip` | 便携版，完整解压后启动，请保留全部文件 |
| `SHA256SUMS.txt` / `verify_release.ps1` | 核对下载文件的大小与 SHA-256；验证脚本不会启动安装程序 |

需要 **Windows 10 / 11 64 位**。游戏识别使用 1920 × 1080 标准坐标，支持常规 16:9 窗口缩放；当前不支持浏览器云游戏。定时任务需要程序与电脑保持运行。

AI 对话需自行配置 DeepSeek 密钥，并按服务商规则计费。搜索和网页读取也会产生相应用量；只打开界面、浏览历史和点选已生成的本地组件不会调用模型。米游社扫码与游戏档案不需要模型密钥。

每次启动异步检查本仓正式版本，更新说明可以在助手里阅读。安装版下载更新会校验大小与 SHA-256，等待当前任务及资源下载空闲后再交给独立安装器。

## Remielle Core · 蕾米埃尔原生运行核心

从 **0.9.0** 开始，战斗状态条和模型输入整理可以使用 C++20。安装器和便携包会带上运行环境，无需另外安装编译工具。旧版无法自动发现这次重编号，取得新安装器后请先关闭小助手，再选原目录升级。

在同一台电脑上，把基准进程限制到两个逻辑处理器，单张 1080p 图像整理成 640 × 640 模型输入的中位耗时从 **2.69 ms** 降至 **1.93 ms**。这只测了图像预处理。完整数据、复测方法和兼容路径见 [Remielle Core](docs/develop/zzz/remielle_core.md)。

## 从源码运行

准备 Python 3.11 和 uv，然后执行：

```powershell
git clone https://github.com/ManSui5201314Love/RemielleAssistant.git
cd RemielleAssistant
uv sync
```

双击根目录 `start.bat`，或在终端运行：

```powershell
$env:PYTHONPATH = 'src'
.venv\Scripts\python.exe src\zzz_od\gui\app.py
```

本地配置保存在 `config/`，请保留自己的配置备份；不要把 API 密钥、米游社凭据或私人聊天上传到仓库。源码不自动替换成发行版。

## 反馈与开源

遇到问题，请在 [GitHub Issues](https://github.com/ManSui5201314Love/RemielleAssistant/issues) 附上软件版本、复现步骤及相关日志，隐去账号凭据和私人对话。离线回归持续在 Windows CI 中执行；离线通过不等于真实游戏所有任务都已验收。

界面排布受到 [March7thAssistant](https://github.com/moesnow/March7thAssistant) 启发，自动化框架与依赖的原作者署名保留在仓库的 `docs/ACKNOWLEDGEMENTS.md` 和 `THIRD_PARTY_NOTICES.md`。感谢原作者与所有贡献者。

代码采用 **GPL-3.0**。蕾米埃尔角色名称与官方形象权利归米哈游所有，图片不因收录进仓库而自动适用代码许可证；原始发布信息保留在 `assets/ui/remielle/README.md`。本项目仅供学习交流，请勿用于商业代练或售卖。
