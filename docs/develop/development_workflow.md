> 本 fork 当前规范：可离线回归放在主仓 `tests/`，以 `uv sync --locked --group dev --python 3.11` 安装，运行 `uv run --no-sync pytest tests`。外置测试仓和 `.env` 仅用于可选截图集成测试。Windows CI 见 `.github/workflows/offline-tests.yml`，不代表已在远端运行通过。

# 开发流程

> 一个功能从立项到交付的端到端链路。AGENTS.md 有 always-on 骨架;本页给详细判据、实例与配套更新规则。
>
> 当前主干只覆盖**游戏自动化功能**(已验证场景:OpenAndEnterGame);历史两仓流程不适用于本 fork，代码与离线测试同仓提交。原流程背景：(backend / 重构 / UI / 模型等只要动了测试仓代码都走这套,不限游戏自动化)。bug 修复 / 性能 / UI / 模型等其他类型见文末「其他类型」,后续补。

## 主干

流程主干采用团队共识的 [superpowers](https://github.com/anthropics/superpowers)(brainstorming → writing-plans → TDD → review → finishing-a-branch);本页只讲**本项目在各阶段要插入的项目特定动作**。

## 游戏自动化功能

以 **OpenAndEnterGame(打开并登录游戏)** 为实例。

### 1. 画面建档(涉及新画面 / 交互时)

**触发**:新增或改变游戏画面、可交互元素时(纯逻辑 / 算法 / 配置改动不用)。按 `zzz-od-dev-screen-onboarding` skill:

- 截图 → `analyze_screen` 客观识别(匹配画面 / area / 全量 OCR)。
- 主观理解 → 建画面文档 `docs/game/screens/<screen>.md`(子态 / 特征 / 可交互元素 / 识别快照)。
- 缺口分析 → 主动建模图形 / 图标按钮(模板 / CV),经 CRUD 工具入 screen_info。
- 归档代表截图到测试仓 `screens/<screen>/<state>.webp`(测试 fixture + 文档溯源)。

> OpenAndEnterGame 实例:登录各子态(ready / 登录服务器中 / 登录成功 / 加载画面 / 大世界)逐一建档 + 建模(含图形按钮如登录页 ◀ 后退)+ 归档 webp。

### 2. 开发

做成 `Application`(放 `src/zzz_od/application/`,经 `ApplicationFactory` 接入)+ `Operation` 节点编排 flow;复用现有配置体系(YAML / `YamlConfig`)与界面(setting card / `YamlConfigAdapter`)。架构细则见 AGENTS.md「功能开发优先路径」。

> OpenAndEnterGame 实例:`OpenAndEnterGame` 是一个编排 `OpenGame` + `EnterGame` 的 **Operation**(被 app 调用进入游戏);`OpenGame` 负责启动游戏进程(及相关系统设置),`EnterGame` 负责屏幕驱动,详见 [zzz/enter_game.md](zzz/enter_game.md)。

### 3. 测试

用留档截图在测试仓补**流程测试**(多帧 / 轮询 / 重试 / 恢复分支)用 `FixtureController`(`MockController` 子类);单节点识别用简单 mock。规范见 [testing/](testing/README.md)。

> OpenAndEnterGame 实例:`test_enter_game_flow.py` 用 `FixtureController` 跑 `EnterGame` 自动登录全流程(ready → 点进入 → 登录服务器中 → 登录成功 → 加载 → 大世界)。

### 4. 提 PR

代码与主仓 `tests/` 同 PR 审查；提交给本 fork 维护者，不要求上游 reviewer 或外置测试仓配对提交。

## 其他类型(后续补充)

尚无足够实例,流程待补;不提前臆造。已知方向:

- **bug 修复**:`systematic-debugging`(定位)→ `zzz-od-dev-deciding-a-fix`(定修法)→ 改 → 回归测试 → PR。
- **性能优化**:定位瓶颈 → 改 → benchmark 验证 → PR。(待实例)
- **UI / GUI**:复用 Fluent widgets / setting card → 视觉 / 交互验证 → PR。(待实例)
- **模型 / 识别**:跨 yolo / dataset 仓训练 → release → 主仓消费。(待实例)
