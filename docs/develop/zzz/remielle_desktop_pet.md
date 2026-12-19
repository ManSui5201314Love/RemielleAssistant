# 蕾米埃尔桌宠与托盘（0.31.0）

桌宠复用首页官方 GIF 与点击弹性动画，不注册系统后台任务，不向游戏发送输入。
主窗口持有 `DesktopPetManager(self)`，将首页人物的 `desktopPetRequested(x, y, pose)` 连接到 `show_pet(QPoint(x, y), pose)`；`return_to_assistant` 连接主窗口显示与激活。初始化后调用 `restore()`，主窗口退出时调用 `shutdown()`。

管理器只创建一个透明独立窗口。右键支持动作、大小、置顶、漫步、下次恢复、暂停、返回助手与关闭。拖动超过 Qt 系统阈值后不会计为点击；首页人物释放在主窗口外才提出创建请求。位置按目标屏幕可用区域限制。

配置存于 `config/remielle_desktop_pet.json`，使用临时文件原子替换；测试可传入临时路径。关闭桌宠清除开启状态，退出助手保留开启状态。恢复开关单独保存；关闭开关不影响当前桌宠。损坏配置回退默认值。GIF 使用已有最多三张缓存限制，未修改原始资源。

离线验证：`$env:PYTHONPATH='src'; $env:QT_QPA_PLATFORM='offscreen'; .venv/Scripts/python.exe -m pytest tests/zzz_od/gui/test_desktop_pet.py tests/zzz_od/gui/test_remielle_home.py -q`。

错误反馈：主窗口先连接 `errorOccurred(str)` 到 InfoBar，再调用 `restore()`；初始化读取错误会在 restore 时发出。`save()` 返回成功与否，失败记录日志并发信号，保留上次配置。原子写入使用同目录随机临时文件、flush/fsync、replace，并在 finally 清理。桌宠重新显示会重启动画。无显示器时位置回退 (0, 0)；屏幕小于窗口时优先保持左上可访问，不能保证完整显示。

工具箱的「更新与陪伴」三项操作在页面宽度小于 720 像素时改为纵向排列；更新按钮调用 UpdateController.check(manual=True)，更新信调用 show_current_notes()，桌宠调用同一个 DesktopPetManager.show_pet()。入口不创建重复控制器或桌宠。

0.31.0 的右键「和蕾米埃尔聊聊」通过 `talk_requested` 打开按需创建的 `PetChatWindow`，独立于主窗口显示；它复用 `RemielleChatInterface` 与唯一 `ChatController`，不另存密钥或对话。关闭小窗不取消生成，退出主程序才统一清理。模型设置、取消与确认规则见 [AI 对话](remielle_ai.md)。

`ApplicationTray` 归主窗口所有，代表整个助手。最小化可隐藏主窗口，桌宠保持原状态；点击图标恢复此前窗口状态。托盘菜单提供打开主窗口、桌宠对话、显示桌宠和退出，退出沿用现有下载取消与服务收尾流程；系统托盘不可用时不隐藏任务栏窗口。原有关闭按钮仍退出程序。
