# 本 fork 与兼容内核上游

本仓产品与贡献目标为 `ManSui5201314Love/RemielleAssistant`。`origin` 指向自己的工作仓；贡献者可配置 `upstream-remielle` 指向本 fork，兼容内核的真正上游使用独立名字，避免自指：

```powershell
git remote add upstream-core https://github.com/OneDragon-Anything/ZenlessZoneZero-OneDragon.git
git remote add upstream-remielle https://github.com/ManSui5201314Love/RemielleAssistant.git
git remote -v
git fetch upstream-core
# 先确认当前树与未提交修改，不直接合并上游整树
git status --short
git log --oneline upstream-core/main -20
git show <候选提交> --stat
git show <候选提交> -- src/one_dragon src/zzz_od
# 在干净隔离分支选择性应用，审查 diff 后再决定提交
git cherry-pick -n <候选提交>
git diff --cached
```

上游默认分支请以 `git remote show upstream-core` 核实。remote 已存在时先核对 URL，勿重复添加。不得覆盖本 fork 自有 UI、安装器与禁用遥测策略；冲突须按当前实现逐处审查。运行主仓离线回归后才可提交，不以整目录覆盖替代审查。依赖升级须有兼容性依据并验证锁文件，不重写 LFS 历史；历史大资产迁移属于另行规划事项。

主仓 `tests/` 为必要回归入口；外置截图测试、训练与数据集仓仅为可选扩展，不是安装或 CI 依赖。上游资源链接仅用于维护与来源说明。
