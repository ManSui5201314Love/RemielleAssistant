<div align="center">

# 蕾米埃尔小助手

绝区零一条龙的界面重制版 · 换上蕾米埃尔的主题、看板娘和定时计划

</div>

---

## 这是什么

把 [绝区零一条龙](https://github.com/OneDragon-Anything/ZenlessZoneZero-OneDragon) 的操作界面按
[三月七小助手](https://github.com/moesnow/March7thAssistant) 的排布重做，换成蕾米埃尔主题，
并在保留原有全部功能的前提下补上定时计划。

**底层一行没动。** 图像识别、自动战斗、空洞寻路、应用注册、事件总线、运行上下文
全部沿用一条龙的原实现；这个项目只改界面层和调度入口，所以上游的识别与自动化改进
可以继续合并进来。

## 界面

<div align="center">

| 浅色 | 深色 |
| --- | --- |
| ![浅色总览](./.github/image/remielle-light.png) | ![深色总览](./.github/image/remielle-dark.png) |

![任务](./.github/image/remielle-tasks.png)
*任务列表与单项详情*

![定时计划](./.github/image/remielle-schedule.png)
*定时计划*

</div>

## 和一条龙的区别

| | 一条龙 | 蕾米埃尔小助手 |
| --- | --- | --- |
| 导航 | 左侧多级菜单 | 重排为总览 / 任务 / 运行 / 定时计划 / 工具五类 |
| 首页 | 运行面板 | 欢迎卡 + 官方壁纸 + 看板娘，下方接账号、任务、电量、下次定时 |
| 任务 | 逐项勾选 | 列表 + 详情两栏，顶部搜索和筛选，显示启用数与上次运行 |
| 定时计划 | 无 | 全局定时，可设单次或周期，跨应用排队，运行中自动顺延 |
| 看板娘 | 无 | 六套官方 Q 版表情包，连点三次换一张 |
| 底层 | — | 完全一致 |

## 定时计划

在「定时计划」页新建计划，选应用、设时间和周期，程序会在到点时把任务排进一条龙的运行队列。
几点约定：

- 时间按运行电脑的本地时间算，不补跑：程序关着、休眠、或错过时段就跳过这一次，不会开机后连补。
- 多个计划撞在同一时刻会排队执行，不会并发争游戏窗口。
- 到点时正在运行别的任务，默认排队等它结束再跑；也可以单独把某个计划设成「忙碌时跳过」。
- 配置存在 `config/schedule.yml`，示例见 [`config/schedule.sample.yml`](./config/schedule.sample.yml)，
  实现说明见 [`docs/develop/one_dragon/schedule.md`](./docs/develop/one_dragon/schedule.md)。

## 功能

一条龙原有的应用都在这，按周期分三类：

- **每日**：兑换码、邮件、每日签到、录像店营业、咖啡店、体力刷本、活跃度奖励、刮刮乐、情报板等
- **每周 / 周期**：丽都周纪、恶名狩猎、随便观、卦象收集、式舆防卫战等
- **挑战与工具**：零号空洞、迷失之地、枯萎之都、锄大地、战斗助手、委托助手、驱动盘分解、通知推送

具体项目以「任务」页实际列表为准（会随一条龙版本变化）。

## 运行

需要 Windows 与 Python 3.11。

```bash
git clone https://github.com/ManSui5201314Love/RemielleAssistant.git
cd RemielleAssistant
uv sync
```

首次运行前按需复制 `env.sample.bat` 为 `env.bat` 配置环境变量，然后：

```bash
set PYTHONPATH=src
.venv\Scripts\python.exe src\zzz_od\gui\app.py
```

或者直接双击根目录的 `start.bat`——它会自己申请管理员权限、检查虚拟环境（缺了就跑 `uv sync`），
再起主界面。启动失败会停住让你看报错。`debug.bat` 也有同样的入口（菜单第 8 项），
还额外带了修环境、装依赖、清缓存的工具。

> 项目路径不要带中文，模型加载会失败。`start.bat` 检测到会给出警告。
>
> `start.bat` 刻意写成纯 ASCII：cmd 按当前代码页解析批处理文件，中文字节很容易把一行撕成
> 乱码命令，这个坑不值得踩。

## 看板娘

首页右侧那只是官方表情包，连点三次换一张，六张轮完回到第一张。
点击时会压扁再弹回，动效参数与三月七小助手一致（70 毫秒压到底，弹簧阻尼 0.30 / 刚度 700）。
想换形象，把 GIF 丢进 `assets/ui/remielle/official/` 即可参与循环，不用改代码。

## 素材与版权

- 角色形象与名称版权归米哈游所有。
- Q 版表情包与壁纸来自绝区零官方公开物料（发布页见
  [`assets/ui/remielle/README.md`](./assets/ui/remielle/README.md)）。官方只说「公开、欢迎下载使用」，
  这不是 MIT / CC0 那类完整开源许可，二次分发或商用需自行确认条款。
- 界面保留可点击的官方发布页署名。

## 免责声明

本项目仅供学习交流。使用本工具产生的一切风险由使用者自行承担。
请勿用于商业代练或售卖。

## 致上游

本项目是 [ZenlessZoneZero-OneDragon](https://github.com/OneDragon-Anything/ZenlessZoneZero-OneDragon)
的界面改造版，界面排布参考 [March7thAssistant](https://github.com/moesnow/March7thAssistant)。
自动化能力几乎全部来自一条龙及其贡献者，感谢他们。
