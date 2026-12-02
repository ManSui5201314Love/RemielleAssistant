# 蕾米埃尔 0.25.0 发行与安装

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

输出位于 `deploy/dist/`：`RemielleAssistant-0.25.0-Windows-x64.zip`、
`RemielleAssistant-Setup-0.25.0.exe`、`SHA256SUMS.txt`。
安装器内部每个文件也有 SHA-256 和大小清单。包清单验证失败不会切换安装目录。

## 隔离检查

```powershell
& .\deploy\dist\RemielleAssistant-Setup-0.25.0.exe --install-to "$PWD\work\isolated-app" --report "$PWD\work\install-report.json"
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
模型、OCR、环境镜像及插件市场协议保持不变，产品帮助、反馈与公告指向本仓。
