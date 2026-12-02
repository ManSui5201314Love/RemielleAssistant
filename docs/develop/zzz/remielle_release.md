# 蕾米埃尔 0.30.0 发行与安装

发行入口为 `zzz_od.win_exe.assistant`，沿用现有 GUI、任务与识别内核，打包自己的 Python 运行时和完整资源。源码入口与旧配置继续兼容。发行版通过本仓 Release 更新，启动时不隐式克隆或覆盖源码。

安装器为 `zzz_od.installer.setup`，不继承旧安装界面或调用旧的一键安装流程。它校验随包附带的清单，先解压到同级临时目录，再切换目录。升级保留用户配置、模型、插件与自定义资源；校验失败或取消不覆盖原安装。目标须为空目录或带有本产品安装标记，避免覆盖其他软件。模型和 Python/OCR 等运行依赖的原有下载地址不变。

公开前执行：相关离线测试、深浅色和设置交互验证、实际冻结构建、从发行压缩包安装到隔离目录、冻结程序无控制器启动检查、资源完整性与敏感文件检查。公开与 Release 上传均只针对 `ManSui5201314Love/RemielleAssistant`。

## 本地构建

在 Windows x64 的 Python 3.11 开发环境中执行：

```powershell
uv sync --group dev
uv run python deploy/build_release.py
```

构建使用 PyInstaller：`RemielleAssistant.spec` 冻结完整第三方运行环境，业务源码和资源放在程序旁；
`RemielleAssistant-Installer.spec` 仅打包本项目的 Qt 安装向导与校验程序，不导入旧安装器。
程序发现工厂时仍读取原目录，账号、任务和 YAML 格式保持不变。

输出位于 `deploy/dist/`：`RemielleAssistant-0.30.0-Windows-x64.zip`、
`RemielleAssistant-Setup-0.30.0.exe`、`SHA256SUMS.txt`。
安装器内部每个文件也有 SHA-256 和大小清单。包清单验证失败不会切换安装目录。

## 隔离检查

```powershell
& .\deploy\dist\RemielleAssistant-Setup-0.30.0.exe --install-to "$PWD\work\isolated-app" --report "$PWD\work\install-report.json"
$env:__COMPAT_LAYER = 'RunAsInvoker'
& "$PWD\work\isolated-app\RemielleAssistant.exe" --ui-smoke "$PWD\work\ui-report.json"
Remove-Item Env:\__COMPAT_LAYER
```

主程序带管理员权限清单；上述兼容环境变量只用于这项离线诊断，让检查保持当前用户权限。安装器按正常权限运行，不设置兼容变量。
`--ui-smoke` 仅注册工厂、加载设置与渲染窗口，明确跳过游戏控制器、输入监听和模型下载；关闭并销毁窗口，释放 Qt 与上下文资源后退出。检查进程返回值应为 0，报告中的 `window_destroyed` 应为 `true`。
不要用正常启动模式代替这项离线检查。真实游戏、模型下载和驱动输入需要用户环境中的单独验证。

## 升级边界

目标为专用空目录或带有 `.remielle-install.json` 的已有安装。先准备新目录、校验文件、复制用户数据，成功后才切换；失败回退。
新版本替换随包程序文件，保留个人配置、模型、插件和用户自行添加的文件。只清理经过绝对路径与专用前缀检查的临时目录。
模型、OCR 和环境镜像下载地址保持不变，产品帮助、反馈与公告指向本仓。0.30.0 已移除插件市场页面、远端市场入口与壁纸模式；底层应用工厂仍用于注册内置任务和兼容已有本地应用。

## 0.30.0 可靠性与既有 3.4 同步

0.30.0 新增任务准备检查、最多保留 30 轮的本地执行报告、失败恢复与状态汇总；设置发现失败会显示重试入口。原作者遥测不再初始化或发送，模型和 OCR 下载增加归档摘要、大小和安全解压校验。主仓 `tests/` 与 Windows 离线 CI 作为常规回归入口。历史异常与大文件治理、依赖主版本迁移和云游戏适配仍需逐项开展。

完整发行版设置 `project.launcher_update_enabled: false`。资源协调器只检查模型，资源管理页不创建旧启动器卡片或下载任务，不请求旧启动器压缩包；冻结程序标题显示产品版本与「独立版」，不查询不存在的 Git 工作树。共享框架在未配置该开关时保留原有启动器更新机制。

既有 3.4 增量同步以上游 `54367e74` 为基线，保留 `e42f6338` 和 `0f51aec9` 的新增内容：挽昼、知更鸟、卡芙卡的角色和战斗模板，头像变体优先级，缺失模板跳过，以及录像店跨皮肤匹配。现有界面、安装器、定时计划与战斗识别并发限制不由上游覆盖。

另外修正艾莲七处状态写入参数：`state` 使用 `自定义-艾莲-快速蓄力`，仅 `states` 条件表达式使用方括号。离线回归加载全部内置战斗配置，校验状态名和新角色头像，不启动战斗或输入设备。

产品版本与发布标签分别使用 `0.30.0`、`v0.30.0`，安装包与便携包文件名统一使用 `0.30.0`。旧发行包保留，下载入口指向最新版本，便于区分和回退。安装目录与配置格式不变。

## 下载后校验

下载本仓发行附件后，运行：

```powershell
powershell -NoProfile -File .\deploy\verify_release.ps1 -File .\RemielleAssistant-Setup-0.30.0.exe -Tag v0.30.0
```

也支持便携 zip。工具从本仓 GitHub Release API 获取同名资产的 SHA256 digest 和大小，缺失或非法元数据会拒绝通过。exe 有签名时必须有效，未签名会明确警告；校验不会启动文件。此校验需要网络，API 无法访问时不能得出通过结论。
