/* 离线界面稿：演示状态与真实控制器分离，不发起任何网络请求。 */
"use strict";
const paths = {
  sidebar: "M3 4h18v16H3ZM9 4v16m-3-12v1m0 3v1",
  home: "M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z",
  tasks:
    "M9 5h10a2 2 0 0 1 2 2v13H3V7a2 2 0 0 1 2-2h1m3-2h6v4H9Zm-2 9 2 2 4-4m-6 8h10",
  run: "M4 4h16v16H4Zm3 5 3 3-3 3m6 0h4",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l3 2",
  tools: "M14 6a5 5 0 0 0-6 6l-5 5 4 4 5-5a5 5 0 0 0 6-6l-4 3-3-3Z",
  chat: "M4 4h16v12H9l-5 4Zm4 5h8m-8 3h5",
  settings:
    "m9 3-1 3-3 1-2 4 2 2v4l3 1 2 3h4l2-3 3-1v-4l2-2-2-4-3-1-1-3Zm6 9a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
  account:
    "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-3a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v3",
  search: "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0Zm-1 5 6 6",
  play: "m7 3 14 9-14 9Z",
  power: "M21 9v6m-3-9H3v12h15ZM7 9v6m4-6v6",
  check: "m5 12 4 4L20 5",
  cup: "M3 6h13v8a5 5 0 0 1-5 5H8a5 5 0 0 1-5-5Zm13 1h2a3 3 0 0 1 0 6h-2M6 3v1m4-1v1",
  gift: "M3 8h18v4H3Zm2 4v9h14v-9M12 8v13m0-13C3 8 4 1 8 3l4 5c9 0 8-7 4-5Z",
  globe:
    "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3c-6 6-6 12 0 18 6-6 6-12 0-18",
  feather: "M3 21 17 7m-9 9C-2 8 16 0 21 3c1 5-7 23-15 13m3-2h6m-3-3v-5",
  folder: "M3 6h7l2 3h9v11H3Z",
  download: "M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 11v6m0-10v1",
  add: "M12 4v16M4 12h16",
  edit: "m4 16 12-12 4 4L8 20H4Zm10-10 4 4",
  bell: "M5 17h14l-2-4V8a5 5 0 0 0-10 0v5Zm5 3h4",
};
const icon = (name) =>
  `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name] || paths.info}"/></svg>`;
const esc = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const asset = "../../assets/ui/remielle/";
const routes = [
  ["overview", "home", "总览"],
  ["tasks", "tasks", "任务"],
  ["run", "run", "运行"],
  ["schedule", "clock", "定时计划"],
  ["tools", "tools", "工具箱"],
  ["chat", "chat", "与蕾米埃尔聊聊"],
  ["account", "account", "账号与米游社"],
];
const tasks = [
  {
    name: "咖啡店",
    desc: "喝杯咖啡，补充今日电量",
    icon: "cup",
    state: "已完成",
    kind: "每日",
    enabled: true,
  },
  {
    name: "体力计划",
    desc: "根据预设顺序完成刷本",
    icon: "power",
    state: "待执行",
    kind: "每日",
    enabled: true,
  },
  {
    name: "录像店营业",
    desc: "安排推荐人，领取营业收益",
    icon: "folder",
    state: "待执行",
    kind: "每日",
    enabled: true,
  },
  {
    name: "刮刮卡",
    desc: "前往嗷呜报刊亭领取奖励",
    icon: "gift",
    state: "待执行",
    kind: "每日",
    enabled: true,
  },
  {
    name: "活跃度奖励",
    desc: "领取今日活跃度奖励",
    icon: "tasks",
    state: "待执行",
    kind: "每日",
    enabled: true,
  },
  {
    name: "恶名狩猎",
    desc: "每周挑战与奖励",
    icon: "play",
    state: "待配置",
    kind: "每周",
    enabled: false,
  },
  {
    name: "零号空洞",
    desc: "根据挑战配置完成每周任务",
    icon: "globe",
    state: "未启用",
    kind: "每周",
    enabled: false,
  },
];
const state = {
  page: "overview",
  task: 1,
  taskFilter: "全部",
  taskQuery: "",
  category: "外观与主题",
  running: false,
  logs: [],
  chat: "welcome",
  busy: false,
  timer: null,
  selected: "",
  question: false,
  questionDone: false,
  custom: "",
  draft: "",
  web: true,
  model: "V4",
  intensity: "羽翼展开",
  schedules: [
    { name: "晚间日常", time: "20:00", repeat: "每天", enabled: true },
    { name: "周末体力", time: "10:00", repeat: "周六、周日", enabled: true },
    {
      name: "下次登录",
      time: "19:00",
      repeat: "仅一次 · 明天",
      enabled: false,
    },
  ],
};
const page = document.querySelector("#page");
let toastTimer;
function toast(text) {
  const node = document.querySelector(".toast");
  node.textContent = text;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (node.hidden = true), 3000);
}
function toggleSidebar(force) {
  const hidden = force === undefined ? !document.body.classList.contains("sidebar-hidden") : !force;
  document.body.classList.toggle("sidebar-hidden", hidden);
  const toggle = document.querySelector("#sidebar-toggle");
  toggle.setAttribute("aria-expanded", String(!hidden));
  toggle.setAttribute("aria-label", hidden ? "显示侧栏" : "隐藏侧栏");
}
function renderIcons(root = document) {
  root
    .querySelectorAll("[data-icon]")
    .forEach((el) => (el.innerHTML = icon(el.dataset.icon)));
}
function switchHtml(checked, label, id = "") {
  return `<label class="switch"><input type="checkbox" aria-label="${label}" ${checked ? "checked" : ""} ${id ? `data-switch="${id}"` : ""}><i></i></label>`;
}
function badge(text) {
  return `<span class="badge ${text === "已完成" ? "success" : text === "失败" ? "error" : ""}">${text}</span>`;
}
function heading(title, description, action = "") {
  return `<div class="page-heading"><div><h1>${title}</h1><p>${description}</p></div>${action}</div>`;
}
function taskRow(task, index) {
  return `<div class="task-row" tabindex="0" role="button" data-task="${index}"><span class="tile-icon ${index % 2 ? "" : "rose"}">${icon(task.icon)}</span><strong>${task.name}</strong><small>${task.desc}</small>${badge(task.state)}<b>›</b></div>`;
}
function overview() {
  return `${heading("总览", "今天的任务与计划，都替你放在这里。", '<span class="muted">演示数据</span>')}<section class="hero"><div class="hero-copy"><span class="badge"><i class="live-dot"></i>准备就绪</span><h1>晚上好，好好市民。</h1><p>把日常交给我，留些时间给喜欢的事。</p><div class="actions"><button class="primary" data-action="start">${icon("play")}开始完整运行</button><button data-page="tasks">查看任务</button><button data-page="schedule">定时计划 ${icon("clock")}</button></div></div><button class="hero-mascot" aria-label="切换蕾米埃尔表情" title="点一下，换个表情"><img src="${asset}official/01.gif" alt="蕾米埃尔官方 Q 版形象"></button></section>
    <div class="stats"><div class="card stat"><div class="stat-title">${icon("power")}电量估算</div><div class="value">180 <span>/ 240</span></div><div class="progress"><i style="width:75%;background:var(--accent)"></i></div><small>示例估算 · 米游社便笺可查询快照</small></div><div class="card stat"><div class="stat-title">${icon("tasks")}今日任务</div><div class="value">1 <span>/ 5 项</span></div><div class="progress"><i style="width:20%"></i></div><small>已启用的每日任务 · 本地运行记录</small></div><div class="card stat"><div class="stat-title">${icon("account")}当前账号</div><div class="value" style="font-size:22px">绳匠 · 主账号</div><small>配置、计划与对话按账号分别保存</small></div><div class="card stat"><div class="stat-title">${icon("clock")}下次定时</div><div class="value">20:00 <span>今天</span></div><small>晚间日常 <button class="link" data-page="schedule">管理计划 ›</button></small></div></div>
    <div class="dashboard"><div class="card"><div class="card-head"><h2>完整运行将执行</h2><button class="link" data-page="tasks">调整任务 ›</button></div><div class="task-rows">${tasks.slice(0, 5).map(taskRow).join("")}</div><div class="card-content"><small>按任务页中的顺序执行，点击可查看详情与设置。</small></div></div><div class="side-cards"><div class="card"><div class="card-head"><h2>最近一次运行</h2>${badge("已完成")}</div><div class="card-content"><small>今天 08:42 · 咖啡店</small><div class="record-line">${icon("check")} 咖啡已领取，记录已保存</div><div class="record-line">${icon("check")} 今日电量估算已更新</div></div></div><div class="card"><div class="card-head"><h2>快捷入口</h2><small>常用功能</small></div><div class="card-content shortcut-grid"><button data-task="1">${icon("power")}体力计划</button><button data-page="account">${icon("account")}米游社</button><button data-page="chat">${icon("chat")}找我聊聊</button><button data-page="tools">${icon("tools")}工具箱</button></div></div><div class="notice">${icon("check")}基础配置已就绪<button class="link" data-page="settings">检查设置 ›</button></div></div></div>`;
}
function taskPage() {
  const t = tasks[state.task];
  const visible = tasks
    .map((v, i) => ({ ...v, index: i }))
    .filter(
      (t) =>
        (state.taskFilter === "全部" ||
          t.kind === state.taskFilter ||
          (state.taskFilter === "待配置" && t.state === "待配置")) &&
        t.name.includes(state.taskQuery),
    );
  return `${heading("任务", "选好要做的事，剩下的交给我。", '<button data-demo="本次运行报告为演示数据">运行报告</button>')}<div class="split"><aside class="card task-sidebar"><input id="task-search" placeholder="搜索任务" aria-label="搜索任务" value="${esc(state.taskQuery)}"><div class="filter-row">${["全部", "每日", "每周", "待配置"].map((x) => `<button data-filter="${x}" class="${state.taskFilter === x ? "active" : ""}">${x}</button>`).join("")}</div><p class="muted" style="font-size:14px;padding:0 10px 6px">日常任务 · ${visible.length} 项</p>${visible.map((task) => `<button class="task-choice ${task.index === state.task ? "active" : ""}" data-task="${task.index}"><span class="tile-icon">${icon(task.icon)}</span><span><strong>${task.name}</strong><small>${task.kind} · ${task.state}</small></span><span>›</span></button>`).join("") || '<div class="empty">没有匹配的任务</div>'}</aside><section class="card task-detail"><div class="detail-top"><span class="tile-icon">${icon(t.icon)}</span><div><h2>${t.name}</h2><small>${t.kind}任务</small></div>${switchHtml(t.enabled, "启用当前任务", "task")}</div><p class="muted">${t.desc}。</p><div class="detail-banner">${icon("info")} ${t.state === "待配置" ? "运行前请先完成任务配置。" : "当前状态：" + t.state + " · 任务记录按账号独立保存。"}</div><div class="actions"><button class="primary" data-action="single">${icon("play")}运行此任务</button><button data-demo="原生版将打开该任务的真实配置页面">${icon("settings")}任务配置</button><button class="quiet" data-demo="演示：任务顺序已调整">↑ 上移</button></div><p class="section-label">任务设置</p><div class="card"><div class="setting-row"><div><p>配置方案</p><small>任务会使用所选配置执行</small></div><select aria-label="配置方案"><option>默认方案</option><option>日常方案</option></select></div><div class="setting-row"><div><p>失败后继续后续任务</p><small>失败会记录在运行报告中</small></div>${switchHtml(true, "失败后继续")}</div><div class="setting-row"><div><p>运行记录</p><small>尚未运行的任务不会标记为已完成</small></div><button data-page="run">查看记录</button></div></div><p class="muted" style="font-size:14px;margin-top:22px">这是布局示例。原生界面保留各任务已有的完整配置项。</p></section></div>`;
}
function runPage() {
  return `${heading("运行", "当前状态与过程，都在这里。", '<button data-modal="run-options">' + icon("settings") + " 运行选项</button>")}<div class="segmented"><button class="active" data-action="current-run">当前运行</button><button data-modal="history">运行记录</button><button data-page="schedule">定时计划</button></div><div class="card run-card"><span class="run-orb">${icon(state.running ? "clock" : "play")}</span><div class="run-info"><h2 id="run-title">${state.running ? "正在运行 · 体力计划" : "准备就绪"}</h2><p id="run-caption">${state.running ? "正在执行演示任务，随时可以停止。" : "已选择 5 项每日任务，按配置中的顺序依次执行。"}</p></div><div class="actions"><button class="primary" data-action="start" ${state.running ? "disabled" : ""}>${icon("play")}开始</button><button data-action="stop" ${state.running ? "" : "disabled"}>停止</button></div></div><div class="card log-panel"><div class="log-toolbar"><strong>实时日志 <span class="badge">本地</span></strong><div class="actions"><button class="link" data-demo="原生版打开本地日志目录">${icon("folder")} 打开目录</button><button class="link" data-action="clear-log">清空显示</button></div></div><div class="log-lines" id="logs">${state.logs.length ? state.logs.map((l) => `<div class="log-line"><time>${l.time}</time><b>INFO</b><span>${esc(l.text)}</span></div>`).join("") : "<span>准备就绪，开始运行后会在这里显示过程。</span>"}</div></div><div class="notice" style="margin-top:16px">${icon("info")}任务结束后的操作、账号轮换与热键沿用已有配置。演示界面不会控制游戏。</div>`;
}
function schedulePage() {
  return `${heading("定时计划", "约好时间，日常就有了安排。", '<button class="primary" data-modal="schedule">' + icon("add") + " 新建计划</button>")}<div class="card schedule-summary"><span class="tile-icon">${icon("clock")}</span><div class="summary-text"><strong>${state.schedules.filter((s) => s.enabled).length} 个计划已开启</strong><p>下一次：今天 20:00 · 晚间日常</p></div><span class="badge success">调度器待命</span></div><div class="schedule-list">${state.schedules.map((s, i) => `<div class="card schedule-card"><div class="schedule-time">${esc(s.time)}<small>${esc(s.repeat)}</small></div><div class="schedule-info"><h3>${esc(s.name)}</h3><p>绳匠 · 主账号　/　日常任务</p><p>忙碌时排队 · 运行结果独立记录</p></div><div class="schedule-actions">${switchHtml(s.enabled, "启用" + s.name, "schedule-" + i)}<button data-edit-schedule="${i}">${icon("edit")} 编辑</button><button class="quiet" data-delete-schedule="${i}" aria-label="删除${esc(s.name)}">×</button></div></div>`).join("") || '<div class="card empty">还没有计划，先约一个时间吧。</div>'}</div><div class="notice" style="margin-top:20px">${icon("info")}定时运行需要电脑和小助手保持开启。暂停、冲突与失败都会如实记录。</div>`;
}
const toolGroups = [
  [
    "游戏与任务",
    [
      ["游戏助手", "战斗与空洞辅助", "play"],
      ["体力计划", "刷本顺序与电量分配", "power"],
      ["预设编队", "管理任务使用的队伍", "account"],
      ["独立应用", "单独运行已有任务", "run"],
      ["鼠标校准", "检查转向与鼠标灵敏度", "tools"],
    ],
  ],
  [
    "管理与陪伴",
    [
      ["米游社", "扫码登录，查看游戏便笺", "account"],
      ["资源管理", "模型、模板与下载状态", "download"],
      ["桌宠", "把蕾米埃尔请到桌面", "feather"],
      ["检查更新", "GitHub 正式版与更新信", "globe"],
      ["关于与鸣谢", "版本、帮助与项目说明", "info"],
    ],
  ],
];
function toolsPage() {
  return `${heading("工具箱", "常用能力放在一起，需要时一眼就能找到。")}<div class="notice" style="margin-bottom:23px">${icon("feather")}我也可以陪你待在桌面。<button class="link" data-demo="原生版可将首页 GIF 拖出窗口开启桌宠">了解桌宠 ›</button></div>${toolGroups.map(([title, entries]) => `<h2 style="margin-bottom:13px">${title}</h2><div class="tools-grid">${entries.map(([name, desc, picture]) => `<button class="card tool-card" ${name === "米游社" ? 'data-page="account"' : name === "体力计划" ? 'data-task="1"' : `data-demo="原生版打开${name}，演示不执行外部操作"`}><span class="tile-icon ${picture === "feather" ? "rose" : ""}">${icon(picture)}</span><span><strong>${name} <span style="float:right;color:var(--muted)">›</span></strong><small>${desc}</small></span></button>`).join("")}</div>`).join("")}`;
}
const categories = [
  ["游戏与操控", "play"],
  ["环境与快捷键", "tools"],
  ["通知与推送", "bell"],
  ["外观与主题", "feather"],
];
function settingRow(title, desc, control) {
  return `<div class="setting-row"><div><p>${title}</p><small>${desc}</small></div>${control}</div>`;
}
function settingsPage() {
  let body = "";
  if (state.category === "外观与主题")
    body = `<div class="card settings-hero"><img src="${asset}app-icon.png" alt=""><div><strong>蕾米埃尔的会客室</strong><small style="display:block">雾白的午后，或夜色里的片刻陪伴。</small></div></div><p class="section-label">主题与显示</p><div class="card">${settingRow("界面主题", "深浅色使用同一套页面布局。", `<select id="setting-theme" aria-label="界面主题"><option value="light" ${document.documentElement.dataset.theme === "light" ? "selected" : ""}>雾白 · 浅色</option><option value="dark" ${document.documentElement.dataset.theme === "dark" ? "selected" : ""}>夜羽 · 深色</option></select>`)}${settingRow("界面语言", "切换后在原生程序中生效。", '<select aria-label="界面语言"><option>简体中文</option></select>')}${settingRow("原有角色动画", "六张官方 GIF 保留，可在首页点按切换。", switchHtml(true, "原有角色动画"))}</div><p class="section-label">窗口与陪伴</p><div class="card">${settingRow("桌宠", "拖动首页的蕾米埃尔到窗口外。", '<button data-demo="演示：原生版将唤出桌宠">请她到桌面</button>')}${settingRow("最小化时进入托盘", "定时计划与桌宠继续运行；关闭主窗口会退出。", switchHtml(true, "最小化时进入托盘"))}</div>`;
  else if (state.category === "游戏与操控")
    body = `<div class="card">${settingRow("游戏路径", "用于启动绝区零。", '<button data-demo="原生版打开文件选择器">选择程序</button>')}${settingRow("游戏区域", "选择当前账号所在的服务器。", '<select aria-label="游戏区域"><option>国服 · 官方</option><option>国际服</option></select>')}${settingRow("后台输入", "按游戏与运行环境选择输入方式。", switchHtml(false, "后台输入"))}</div><div class="notice">${icon("info")}输入、画面与按键配置继续由原设置页管理。</div>`;
  else if (state.category === "环境与快捷键")
    body = `<div class="card">${settingRow("启动 / 暂停", "在游戏或其他窗口中也可以使用。", '<button data-demo="演示：快捷键录制">F9</button>')}${settingRow("立即停止", "遇到异常时停止当前任务。", '<button data-demo="演示：快捷键录制">F10</button>')}${settingRow("下载代理", "用于资源下载与更新。", '<input type="text" aria-label="下载代理" placeholder="留空使用系统连接">')}</div>`;
  else
    body = `<div class="card">${settingRow("任务完成通知", "保留原有通知渠道与测试能力。", switchHtml(true, "任务完成通知"))}${settingRow("推送渠道", "配置后先发送测试通知。", '<select aria-label="推送渠道"><option>暂未配置</option><option>自定义 Webhook</option></select>')}${settingRow("测试通知", "演示页面不会发送真实通知。", '<button data-demo="这是一条演示通知，没有向外部服务发送消息">发送测试</button>')}</div>`;
  return `${heading("设置", "按照你的习惯，安排这个小小的会客室。", '<span class="muted">修改后自动保存</span>')}<div class="settings-layout"><aside class="settings-categories">${categories.map(([title, picture]) => `<button class="category-btn ${state.category === title ? "active" : ""}" data-category="${title}">${icon(picture)}${title}</button>`).join("")}<div class="section-label" style="padding:15px 13px">0.31.0 · 源码界面稿</div></aside><section class="settings-content"><h2>${state.category}</h2><p>设置项与原生界面保持对应，演示值不影响本机配置。</p>${body}</section></div>`;
}
function accountPage() {
  return `${heading("账号与米游社", "让账号信息留在正确的位置。", '<button data-modal="account">' + icon("account") + " 管理本地账号</button>")}<div class="account-grid"><div class="card account-info"><span class="account-avatar">绳</span><h2>绳匠 · 主账号</h2><p class="muted">当前小助手配置 01</p><div class="detail-banner">${icon("check")}米游社已连接 · 演示角色</div><p class="muted" style="font-size:14px">绝区零　/　国服　/　UID 已隐藏</p><div class="actions" style="margin-top:20px"><button class="primary" data-modal="qr">重新扫码</button><button data-demo="便笺已刷新（演示快照）">刷新便笺</button></div><p class="muted" style="font-size:14px;margin-top:25px">原生程序仅使用扫码登录。凭据加密保存在本机，AI 只能读取清理后的摘要。</p></div><div class="card account-info"><div class="card-head" style="padding:0"><h2>今日便笺</h2><span class="badge">演示快照</span></div><div class="notes-grid"><div class="note-tile">电量<strong>180 / 240</strong><div class="progress"><i style="width:75%;background:var(--accent)"></i></div></div><div class="note-tile">活跃度<strong>200 / 400</strong><div class="progress"><i style="width:50%"></i></div></div><div class="note-tile">刮刮卡<strong style="font-size:17px">已刮</strong></div><div class="note-tile">录像店<strong style="font-size:17px">营业中</strong></div></div><p class="muted" style="font-size:14px;margin-top:17px">接口快照与自动任务的完成记录分别显示。</p></div></div>`;
}
function toolStep(title, detail, status = "已返回") {
  return `<details class="tool-step"><summary>${icon(status === "失败" ? "info" : "check")}<span>${title}</span>${badge(status)}</summary><div>${detail}</div></details>`;
}
function questionCard() {
  return `<div class="card question"><p class="eyebrow">请你选择</p><h3>计划每天几点开始？</h3><div class="options">${[
    ["morning", "早晨 09:00", "开始一天之前，先处理日常。"],
    ["evening", "晚上 20:00", "电脑和小助手需要保持开启。"],
  ]
    .map(
      ([id, title, desc], i) =>
        `<button class="option ${state.selected === id ? "active" : ""}" data-option="${id}"><span class="number">0${i + 1}</span><span>${title}<small>${desc}</small></span></button>`,
    )
    .join(
      "",
    )}</div><input id="custom-answer" placeholder="有别的想法？也可以自己填写" aria-label="自行填写回答" value="${esc(state.custom)}"><div class="actions"><small>回答后继续；操作会另行确认。</small><button data-action="skip-question">跳过</button><button class="primary" id="answer-button" data-action="answer" ${state.selected || state.custom.trim() ? "" : "disabled"}>提交回答</button></div></div>`;
}
function chatContent() {
  if (state.chat === "welcome")
    return `<div class="chat-welcome"><img src="${asset}app-icon.png" alt="蕾米埃尔"><h2>又见面了，好好市民。</h2><p>今天的问答游戏，由你先出题。</p><div class="prompt-grid">${[
      [
        "chat",
        "聊聊今天",
        "给今天留一点轻松的时间。",
        "蕾米埃尔，今天有点累，陪我聊聊吧。",
      ],
      [
        "tasks",
        "看看今日任务",
        "先看记录，再安排日常。",
        "帮我看看今天的任务记录",
      ],
      [
        "clock",
        "一起安排日常",
        "时间由你决定，我来记好。",
        "帮我安排一个晚上的日常计划",
      ],
    ]
      .map(
        ([picture, title, desc, prompt]) =>
          `<button class="prompt-card" data-prompt="${prompt}"><span>${icon(picture)}</span><strong>${title}　›</strong><small>${desc}</small></button>`,
      )
      .join("")}</div></div>`;
  return `<div class="message user">${esc(state.chat === "custom" ? state.lastPrompt : "看看今天的任务，再安排一个晚上的计划。")}</div><div class="message"><div class="author"><img src="${asset}app-icon.png" alt="">蕾米埃尔<span style="margin-left:auto">${state.busy ? "正在回应" : ""}</span></div><p>先看看记录，免得让你白忙一场。</p>${toolStep("查看本地任务记录", "咖啡店已经完成，其余 4 项每日任务等待运行。")}${toolStep("读取米游社便笺", state.chat === "error" ? "米游社暂时不可用，未获得新的快照。可以稍后重试。" : "电量 180 / 240，活跃度 200 / 400。仅为演示快照。", state.chat === "error" ? "失败" : "已返回")}<p id="stream-text">${state.busy ? "" : state.chat === "error" ? "米游社这次没有回应，我不会把旧数据当成刚查到的结果。先按本地记录看，咖啡店已经完成；便笺可以等连接恢复后再查。" : "咖啡店已经完成，剩下的日常还没有运行。晚上当然可以，不过具体几点开始，要由你来定。"}</p>${state.question ? questionCard() : ""}${state.questionDone ? '<div class="detail-banner">回答已记录。原生版会在保存计划前再次请求操作确认。</div>' : ""}</div>`;
}
function chatPage() {
  return `<div class="chat-layout"><aside class="chat-history"><button data-action="new-chat">${icon("add")} 新对话</button><p class="section-label" style="margin:0 10px 9px">最近对话</p>${[
    ["tools", "今天的日常安排"],
    ["error", "便笺查询失败"],
    ["question", "安排一个运行时间"],
  ]
    .map(
      ([id, title]) =>
        `<button class="nav-item ${state.chat === id ? "active" : ""}" data-chat="${id}">${title}</button>`,
    )
    .join(
      "",
    )}<p class="muted">对话仅保存在这台电脑</p></aside><section class="chat-main"><div class="chat-top"><img class="avatar" src="${asset}app-icon.png" alt=""><div><h3>蕾米埃尔</h3><small>${state.model}　·　${state.intensity}　·　联网${state.web ? "已开启" : "已关闭"}</small></div><button class="quiet" data-action="new-chat" aria-label="新对话">${icon("add")}</button><button class="quiet" data-modal="ai-settings" aria-label="对话设置">${icon("settings")}</button></div><div class="chat-scroll">${chatContent()}</div><div class="state-note ${state.chat === "error" ? "error" : ""}">${state.busy ? "正在读取工具结果…" : state.question ? "请先回答上方的问题。" : ""}</div><div class="composer"><textarea id="chat-input" aria-label="对话输入框" placeholder="给蕾米埃尔发消息" ${state.question ? "disabled" : ""}>${esc(state.draft)}</textarea><div class="composer-actions"><button data-modal="ai-settings">${icon("globe")}联网${state.web ? "开启" : "关闭"}</button><button data-modal="ai-settings">${icon("feather")}${state.intensity}</button><button class="send" data-action="${state.busy ? "cancel" : "send"}" aria-label="${state.busy ? "停止生成" : "发送消息"}" ${!state.busy && (state.question || !state.draft.trim()) ? "disabled" : ""}>${state.busy ? "■" : "↑"}</button></div></div><div class="input-hint">Enter 发送 · Shift+Enter 换行　/　AI 生成内容，任务操作会先向你确认。</div></section></div>`;
}
function render() {
  document.querySelector("#breadcrumb").textContent =
    `工作台 / ${[...routes, ["settings", "", "设置"]].find((r) => r[0] === state.page)[2]}`;
  page.innerHTML = {
    overview,
    tasks: taskPage,
    run: runPage,
    schedule: schedulePage,
    tools: toolsPage,
    settings: settingsPage,
    account: accountPage,
    chat: chatPage,
  }[state.page]();
  document
    .querySelectorAll(".navigation [data-page]")
    .forEach((el) =>
      el.classList.toggle("active", el.dataset.page === state.page),
    );
  renderIcons(page);
  page.style.overflow = state.page === "chat" ? "hidden" : "auto";
}
function navigate(route) {
  if (![...routes.map((r) => r[0]), "settings"].includes(route)) return;
  state.page = route;
  render();
  page.scrollTop = 0;
}
function modal(title, content) {
  document.querySelector("#modal-content").innerHTML =
    `<div class="modal-heading"><h2>${title}</h2><button data-action="close-modal" aria-label="关闭">×</button></div>${content}`;
  document.querySelector("#modal").showModal();
}
function showModal(kind, index) {
  if (kind === "schedule") {
    const s = index === undefined ? null : state.schedules[index];
    modal(
      s ? "编辑定时计划" : "约一个运行时间",
      `<form id="schedule-form" class="modal-form" data-index="${index ?? ""}"><label>计划名称<input name="name" required maxlength="50" value="${esc(s?.name ?? "")}" placeholder="例如：晚间日常"></label><label>执行时间<input type="time" name="time" required value="${s?.time ?? "20:00"}"></label><label>重复方式<select name="repeat">${["每天", "周六、周日", "仅一次 · 明天"].map((v) => `<option ${s?.repeat === v ? "selected" : ""}>${v}</option>`).join("")}</select></label><p class="muted">绳匠 · 主账号 / 日常任务 / 忙碌时排队</p><div class="actions"><button type="button" data-action="close-modal">取消</button><button class="primary">保存计划</button></div></form>`,
    );
  } else if (kind === "ai-settings")
    modal(
      "对话设置",
      `<form id="ai-form" class="modal-form"><p class="muted">让回答的节奏，适合眼前的事。</p><label>DeepSeek 模型<select name="model"><option ${state.model === "V4" ? "selected" : ""}>V4</option><option ${state.model === "V4 Pro" ? "selected" : ""}>V4 Pro</option></select></label><label>结使化程度<select name="intensity">${["从容应答", "微光共鸣", "羽翼展开", "结使化"].map((v) => `<option ${state.intensity === v ? "selected" : ""}>${v}</option>`).join("")}</select></label><div class="setting-row" style="padding:12px 0"><div><p>联网搜索</p><small>搜索与网页读取按供应商规则计费。</small></div><label class="switch"><input name="web" type="checkbox" ${state.web ? "checked" : ""}><i></i></label></div><label>密钥<input type="password" disabled placeholder="界面稿不收集密钥，请在原生程序中设置"></label><div class="actions"><button type="button" data-action="close-modal">取消</button><button class="primary">保存设置</button></div></form>`,
    );
  else if (kind === "qr")
    modal(
      "连接米游社",
      `<p class="muted">用米游社 App 扫码，再在手机上确认。</p><div class="qr-placeholder">演示界面<br>不生成可登录的二维码</div><p class="muted">请在原生小助手里使用真实扫码登录。现有凭据不会被此演示修改。</p><div class="actions" style="justify-content:flex-end;margin-top:20px"><button data-action="close-modal">知道了</button></div>`,
    );
  else if (kind === "account")
    modal(
      "当前账号",
      `<div class="detail-banner">绳匠 · 主账号 / 配置 01</div><p class="muted">原生版可新增、切换和管理账号。演示不会读取本机配置。</p><div class="actions" style="margin-top:20px"><button data-page="account" data-close-modal="true">查看米游社</button><button data-action="close-modal">关闭</button></div>`,
    );
  else if (kind === "run-options")
    modal(
      "运行选项",
      `<div class="card">${settingRow("结束后操作", "仅在配置的条件下执行。", '<select aria-label="结束后操作"><option>保持小助手开启</option><option>关闭游戏</option></select>')}${settingRow("多账号轮换", "按配置顺序运行。", switchHtml(false, "多账号轮换"))}</div><p class="muted" style="margin-top:15px">演示设置不会写入本机。</p><div class="actions" style="margin-top:15px"><button class="primary" data-action="close-modal">完成</button></div>`,
    );
  else
    modal(
      "运行记录",
      `<div class="detail-banner">今天 08:42 · 咖啡店 · 已完成</div><p class="muted">示例记录。原生版将呈现真实任务结果。</p><button style="margin-top:20px" data-action="close-modal">关闭</button>`,
    );
}
function send() {
  if (state.busy || state.question || !state.draft.trim()) return;
  state.lastPrompt = state.draft;
  state.draft = "";
  state.chat = "custom";
  state.busy = true;
  state.questionDone = false;
  render();
  const text =
    "看到了，好好市民。这是界面里的演示回应。真正的任务记录和安排，我会在原生小助手中查清楚，再和你确认。";
  let pos = 0;
  clearInterval(state.timer);
  state.timer = setInterval(() => {
    pos += 2;
    const node = document.querySelector("#stream-text");
    if (node) node.textContent = text.slice(0, pos);
    if (pos >= text.length) {
      clearInterval(state.timer);
      state.busy = false;
      state.chat = "question";
      state.question = true;
      render();
    }
  }, 30);
}
function setTheme(value) {
  document.documentElement.dataset.theme = value;
  document.querySelector("#theme").textContent =
    value === "dark" ? "切换浅色" : "切换深色";
  try {
    localStorage.setItem("remielle-design-theme", value);
  } catch {
    /* 本地文件可能禁止存储，当前页仍可切换。 */
  }
  if (state.page === "settings") render();
}
document.querySelector("#navigation").innerHTML = routes
  .map(
    ([id, picture, title]) =>
      `<button class="nav-item" data-page="${id}"><span data-icon="${picture}">${icon(picture)}</span><span>${title}</span>${id === "schedule" ? '<small class="count">2</small>' : ""}</button>`,
  )
  .join("");
document.addEventListener("click", (event) => {
  const el = event.target.closest("button,[data-task]");
  if (!el) return;
  if (el.dataset.page) {
    if (el.dataset.closeModal) document.querySelector("#modal").close();
    navigate(el.dataset.page);
  } else if (el.dataset.task !== undefined) {
    state.task = Number(el.dataset.task);
    navigate("tasks");
  } else if (el.dataset.filter) {
    state.taskFilter = el.dataset.filter;
    render();
  } else if (el.dataset.category) {
    state.category = el.dataset.category;
    render();
  } else if (el.dataset.demo) toast(el.dataset.demo);
  else if (el.dataset.modal) showModal(el.dataset.modal);
  else if (el.dataset.editSchedule !== undefined)
    showModal("schedule", Number(el.dataset.editSchedule));
  else if (el.dataset.deleteSchedule !== undefined) {
    state.schedules.splice(Number(el.dataset.deleteSchedule), 1);
    render();
    toast("演示计划已删除");
  } else if (el.dataset.prompt) {
    state.draft = el.dataset.prompt;
    render();
    document.querySelector("#chat-input").focus();
  } else if (el.dataset.chat) {
    clearInterval(state.timer);
    state.busy = false;
    state.chat = el.dataset.chat;
    state.question = state.chat === "question";
    state.questionDone = false;
    render();
  } else if (el.dataset.option) {
    state.selected = el.dataset.option;
    state.custom = "";
    render();
  } else if (el.dataset.action) {
    const action = el.dataset.action;
    if (action === "close-modal") document.querySelector("#modal").close();
    if (action === "start" || action === "single") {
      state.running = true;
      state.logs.push(
        { time: "20:00:01", text: "演示：开始执行日常任务。" },
        { time: "20:00:02", text: "演示：咖啡店已完成，进入体力计划。" },
      );
      navigate("run");
    }
    if (action === "stop") {
      state.running = false;
      state.logs.push({
        time: "20:00:03",
        text: "演示任务已停止，未标记为完成。",
      });
      render();
    }
    if (action === "clear-log") {
      state.logs = [];
      render();
    }
    if (action === "new-chat") {
      clearInterval(state.timer);
      state.busy = false;
      state.chat = "welcome";
      state.question = false;
      state.questionDone = false;
      state.draft = "";
      render();
    }
    if (action === "send") send();
    if (action === "cancel") {
      clearInterval(state.timer);
      state.busy = false;
      state.chat = "tools";
      render();
      toast("演示生成已停止");
    }
    if (action === "answer" || action === "skip-question") {
      state.question = false;
      state.questionDone = true;
      render();
      toast(action === "answer" ? "回答已提交（演示）" : "已跳过（演示）");
    }
  }
});
document.addEventListener("input", (event) => {
  if (event.target.id === "nav-search") {
    const query = event.target.value.trim();
    document
      .querySelectorAll("#navigation .nav-item")
      .forEach(
        (button) => (button.hidden = !button.textContent.includes(query)),
      );
  }
  if (event.target.id === "task-search") {
    const pos = event.target.selectionStart;
    state.taskQuery = event.target.value;
    render();
    const input = document.querySelector("#task-search");
    input.focus();
    input.setSelectionRange(pos, pos);
  }
  if (event.target.id === "chat-input") {
    state.draft = event.target.value;
    document.querySelector(".send").disabled =
      !state.draft.trim() || state.question;
  }
  if (event.target.id === "custom-answer") {
    state.custom = event.target.value;
    state.selected = "";
    document
      .querySelectorAll(".option")
      .forEach((node) => node.classList.remove("active"));
    document.querySelector("#answer-button").disabled = !state.custom.trim();
  }
});
document.addEventListener("change", (event) => {
  if (event.target.id === "setting-theme") setTheme(event.target.value);
  const id = event.target.dataset.switch;
  if (id === "task") tasks[state.task].enabled = event.target.checked;
  if (id?.startsWith("schedule-")) {
    state.schedules[Number(id.slice(9))].enabled = event.target.checked;
    render();
  }
});
document.querySelector("#sidebar-toggle").addEventListener("click", () => toggleSidebar());
document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && event.shiftKey && event.code === "KeyB") {
    event.preventDefault(); toggleSidebar();
  }
  if (event.ctrlKey && event.code === "KeyK") {
    event.preventDefault(); toggleSidebar(true); document.querySelector("#nav-search").focus();
  }
  if (
    event.target.id === "chat-input" &&
    event.key === "Enter" &&
    !event.shiftKey &&
    !event.isComposing
  ) {
    event.preventDefault();
    send();
  }
  if (
    event.target.matches("[role=button][data-task]") &&
    (event.key === "Enter" || event.key === " ")
  ) {
    event.preventDefault();
    state.task = Number(event.target.dataset.task);
    navigate("tasks");
  }
});
document.addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.target;
  const data = new FormData(form);
  if (form.id === "schedule-form") {
    const value = {
      name: String(data.get("name")).trim(),
      time: data.get("time"),
      repeat: data.get("repeat"),
      enabled: true,
    };
    if (!value.name) {
      toast("请填写计划名称");
      return;
    }
    if (form.dataset.index === "") state.schedules.push(value);
    else
      state.schedules[Number(form.dataset.index)] = {
        ...value,
        enabled: state.schedules[Number(form.dataset.index)].enabled,
      };
  } else if (form.id === "ai-form") {
    state.model = data.get("model");
    state.intensity = data.get("intensity");
    state.web = data.has("web");
  }
  document.querySelector("#modal").close();
  render();
  toast("演示设置已保存，不影响本机配置");
});
document
  .querySelector("#theme")
  .addEventListener("click", () =>
    setTheme(
      document.documentElement.dataset.theme === "light" ? "dark" : "light",
    ),
  );
document.querySelector("#compact").addEventListener("click", () => {
  document.body.classList.toggle("compact");
  document.querySelector("#compact").textContent =
    document.body.classList.contains("compact") ? "恢复宽窗" : "窄窗预览";
});
let pose = 1;
document.addEventListener("click", (event) => {
  const mascot = event.target.closest(".hero-mascot");
  if (mascot) {
    pose = (pose % 6) + 1;
    mascot.querySelector("canvas")?.remove();
    const image = mascot.querySelector("img");
    image.hidden = false;
    image.src =
      asset + "official/" + String(pose).padStart(2, "0") + ".gif";
  }
});
try {
  setTheme(
    localStorage.getItem("remielle-design-theme") === "dark" ? "dark" : "light",
  );
} catch {
  setTheme("light");
}
renderIcons();
render();

const motionPreference = matchMedia("(prefers-reduced-motion: reduce)");
function syncMascotMotion() {
  const mascot = document.querySelector(".hero-mascot");
  const image = mascot?.querySelector("img");
  if (!image || !motionPreference.matches || !image.complete || !image.naturalWidth) return;
  mascot.querySelector("canvas")?.remove();
  const canvas = document.createElement("canvas");
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  canvas.setAttribute("aria-hidden", "true");
  canvas.getContext("2d").drawImage(image, 0, 0);
  mascot.append(canvas);
  image.hidden = true;
}
document.addEventListener("load", event => {
  if (event.target.matches?.(".hero-mascot img")) syncMascotMotion();
}, true);
motionPreference.addEventListener("change", () => { render(); });
