# 定时任务

定时任务保存到全局 `config/schedule.yml`，按电脑本地时间执行现有应用。
每项绑定明确的账号实例、应用 ID 和已有应用组 ID；默认应用组为 `one_dragon`。
整套任务仍通过已注册的默认任务应用运行，不创建另一套任务流程。

## 配置与数据安全

`ScheduleTask` 是经过校验的数据类，支持每日、每周和指定日期的一次性计划。
每周计划使用 1 到 7 表示周一到周日。时间保存为 `HH:mm`，一次性日期保存为
`YYYY-MM-DD`。忙碌策略为 `queue`（排队）或 `skip`（跳过）。

`ScheduleConfig` 继承 `YamlConfig`，提供 `tasks`、`get_task`、`upsert`、`remove`、
`set_enabled` 和 `save_tasks`。读取返回深拷贝，调用方通过保存接口提交修改。
`last_trigger_at` 保存已经领取的执行时间，`last_status` 与 `last_message` 保存最近状态。
修改先写同目录临时文件、刷新到磁盘，再原子替换正式文件；失败时内存和原文件保持原样。

配置结构损坏、字段无效或版本不支持时，`load_error` 给出错误，配置拒绝写入。
宿主应展示错误和原文件路径，允许用户修复文件后重新加载，不能用空列表覆盖源文件。

## 调度语义

`ScheduleService(config, launch, is_busy, clock)` 不依赖 Qt。
所有方法由同一宿主线程调用；`launch` 返回标准 `concurrent.futures.Future`，
执行结果由下次 `tick` 在宿主线程收口，后台线程不直接写配置。

- `tick(now=None)`：收口 Future、取消失效队列、检查当前分钟并提交空闲请求。
- `run_now(task_id)`：手动运行，可运行禁用计划，仍遵守忙碌策略。
- `cancel_pending(task_id=None)`：取消一个计划或所有尚未启动的请求，返回取消数量。
- `shutdown()`：禁止后续启动并取消全部等待项；当前运行的停止由宿主负责。
- `next_run(task, now)`：计算下一次时间供界面展示。
- `pending_count`、`running_task_id`、`tasks`：只读查询。
- `upsert`、`remove`、`set_enabled`：保存配置并立即清理对应等待请求。

服务跳过构造时所在分钟，只在之后发生分钟变化时判断当前时间。
程序关闭、电脑睡眠或调度暂停期间错过的分钟不补跑。
一次性任务过期后禁用并记录 `expired`，保留在列表中供用户检查。
到点领取时先保存 `last_trigger_at`，保存失败不执行且向宿主抛出错误；
同一分钟后续 tick 可重新尝试未成功保存的项。
比较领取时间时也防止电脑时钟倒退重放旧计划。

同一分钟多个任务按配置列表顺序领取。前一个请求已预留运行位置时，后续项也视为忙碌：
排队策略加入 FIFO，跳过策略记录 `skipped`。每个计划最多保留一个等待请求。
已经领取的一次性任务立即禁用，但仍可执行这一次等待请求。
手动运行恰好位于自动触发分钟时，同时领取该时间槽，避免随后自动重复运行。

执行中保持 Future 占用，直到线程真正返回。结果中的 `finish_reason` 支持字符串和
枚举值：`COMPLETED` 记录 `completed`，`FAILED`/`NOT_STARTED` 记录 `failed`，
`STOPPED` 或取消的 Future 记录 `cancelled`。启动异常、Future 异常和未知结果均记录失败。
用户编辑、禁用或删除计划会取消该计划之前的等待请求；执行中的请求不被修改强制终止。
删除后不会恢复计划，编辑后的新计划也不会继承旧执行的终态。

等待队列属于本次进程，不恢复离线队列。领取记录已经持久化，重启不会重放已领取的分钟。
服务首次 `tick` 或首次手动运行之前，将旧进程留下的 `queued`/`running` 状态保存为
`interrupted`，说明上次运行已经中断、没有恢复上次排队或执行的任务。
此恢复保留 `last_trigger_at`、启用状态和其他计划字段，不触发旧任务。
恢复写入失败时向宿主抛出错误并阻止新启动；下次调用继续尝试恢复。
损坏配置仍保持只读，恢复流程不能覆盖源文件。

## 宿主接入

Qt 宿主可每秒调用 `tick`，服务必须挂在主窗口或全局上下文而不是单个页面上。
宿主展示配置和写入错误，负责刷新列表、周历与下次运行摘要。
`is_busy` 必须把暂停、初始化、运行和线程收尾都视为占用，不能只判断 STOP 状态。
取得统一运行权后，启动入口切换到指定账号实例，再调用现有应用运行接口。
整套任务指定单个实例时应复用现有临时实例筛选并在完成后恢复，不能永久改变用户设置。
用户停止当前执行时先调用 `cancel_pending()`，再停止应用，防止收尾后又启动下一项。
关闭应用时先关闭定时器、调用 `shutdown`，再执行现有上下文清理。

## 验证

默认离线回归位于主仓 `tests/one_dragon/base/operation/application/test_schedule_service.py`、
`tests/zzz_od/gui/test_remielle_schedule.py`，以及 `tests/zzz_od/gui/services/test_schedule_controller.py`。
在主仓执行 `uv run --no-sync pytest tests`，不需要外置截图仓、不运行游戏。
覆盖配置损坏保护、原子写入失败、CRUD、时间校验、每日/每周/一次性时间、过期、
重启去重、旧运行状态恢复及恢复失败保护、时间倒退、同分钟 FIFO、忙碌跳过、修改取消、
用户取消、Future 结果与异常。
