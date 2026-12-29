"use strict";
const $ = (s) => document.querySelector(s);
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const paths = {
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  folder: "M3 7h18l-2 13H5L3 7ZM3 7V4h6l2 3M12 10v7m-3-3h6",
  sparkle:
    "m10 3 2.4 6.4L19 12l-6.6 2.6L10 21l-2.4-6.4L1 12l6.6-2.6L10 3Zm9 0v6m-3-3h6",
  film: "M3 4h18v16H3zM7 4v16M17 4v16M3 9h4m10 0h4M3 15h4m10 0h4",
  align: "M4 6h16M4 11h10M4 16h7m8-3v8m-4-4h8",
  shield: "M12 2 3 6v6c0 5 5 8 9 10 4-2 9-5 9-10V6z M8 12l3 3 5-6",
  search: "M17 17 22 22M19 11a8 8 0 1 1-16 0 8 8 0 1 1 16 0",
  copy: "M9 9h12v12H9z M5 15H3V3h12v2",
  refresh: "M4 10a8 8 0 0 1 14-4l2 3m0-6v6h-6m6 5a8 8 0 0 1-14 4l-2-3m0 6v-6h6",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.25",
  monitor: "M3 4h18v13H3z M12 17v4m-5 0h10",
  error: "M12 3 1.8 20h20.4L12 3Zm0 6v4m0 3v.3",
  eye: "M2 12Q12 -3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  doc: "M5 3h10l4 4v14H5z M9 11h6m-6 5h4",
  keyboard: "M2 5h20v14H2z M6 9h1m4 0h1m4 0h1m-11 3h1m4 0h1m5 0h1m-10 4h8",

  grid: "M3 4h18v16H3z M3 9h18 M9 9v11",
  people:
    "M15 21v-2a6 6 0 0 0-6-6H8a6 6 0 0 0-6 6v2 M12.5 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M16 3.5a4 4 0 0 1 0 7.5 M17 14q5 1 5 7",
  time: "M3 6v5h5 M3 11a9 9 0 1 1 2 7 M12 6v6l4 2",
  plus: "M12 4v16 M4 12h16",
  x: "m6 6 12 12 M6 18 18 6",
  trash: "M3 6h18 M9 6V3h6v3 M6 6l1 15h10l1-15 M10 10v7m4-7v7",
  import: "M12 16V3m-5 5 5-5 5 5 M4 14v6h16v-6",
  send: "m3 10 18-7-7 18-3-8-8-3z M11 13 21 3",
  rotate: "M3 7h17l-4-4m5 14H4l4 4 M3 7v4m18 6v-4",
  globe:
    "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0 M3 12h18 M12 2.5q-8 9.5 0 19 8-9.5 0-19",
  check: "m4 12 5 5L20 6",
  question:
    "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2 M12 17h.01",
  arrow: "M6 18 18 6 M8 6h10v10",
  chevron: "m6 9 6 6 6-6",
  play: "M8 5v14l11-7Z",
  video: "M2 5h14v14H2z M16 10l6-3v10l-6-3",
  stop: "M5 5h14v14H5Z",
  lock: "M5 10h14v11H5Z M8 10V7a4 4 0 0 1 8 0v3",
};
function ico(n) {
  return (
    '<svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><path d="' +
    paths[n] +
    '"/></svg>'
  );
}
const all = (q, r = document) => Array.from(r.querySelectorAll(q));
const session = $('meta[name="local-session"]')?.content || "";
const mediaKey = $('meta[name="local-media"]')?.content || "";
const privacy = {
  only_you: "仅自己",
  friends: "好友",
  followers: "粉丝",
  everyone: "所有人",
};
const labels = {
  draft: "待发布",
  working: "处理中",
  queued: "排队中",
  scheduled: "已安排",
  followers: "粉丝可见",
  committed: "提交中",
  submitted: "已提交",
  failed: "失败",
  uncertain: "待核对",
  ready: "已就绪",
  review: "审核中",
  everyone: "已公开",
  friends: "好友可见",
  only_you: "仅自己",
  removed: "已移除",
  sample: "已演练",
};
const tabs = [
  ["queue", "grid", "发布工作台"],
  ["accounts", "people", "账号管理"],
  ["history", "time", "发布记录"],
];
const root = $("#app"),
  dlg = $("#modal");
const blank = () => ({
  jobs: [],
  accounts: [],
  busy: "",
  message: "",
  batch: [],
  version: -1,
  revision: 0,
  feedback: 0,
});
let live = blank(),
  s = live,
  tab = "queue",
  selected = new Set(),
  demo = false,
  offline = !session,
  importing = false;
let undo = null,
  search = "",
  filter = "all",
  noticeTimer,
  confirmFn,
  preflight = 0,
  localStep = "",
  currentImport = null,
  relink = null,
  hideResult = false,
  renderLater = false;
let lastSeen = 0,
  first = true,
  viewBeforeDemo,
  mutation = Promise.resolve(),
  attempts = 0,
  requestId = 0,
  lastStateId = 0;
const editing = new Map(),
  timers = new Map();
const account = (id) => s.accounts.find((a) => a.id === id);
const lookup = (id) => s.jobs.find((j) => j.id === id);
const editable = (j) => j && ["draft", "failed"].includes(j.status);
const queue = () =>
  s.jobs.filter((j) => !["submitted", "uncertain"].includes(j.status));
const records = () =>
  s.jobs.filter((j) => ["failed", "submitted", "uncertain"].includes(j.status));
const picked = () => queue().filter((j) => editable(j) && selected.has(j.id));
const blocked = (j) => j.blocked?.[j.account];
const problem = (j) =>
  j.missing
    ? "找不到原视频"
    : expired(j)
      ? "计划时间已过"
      : duplicateDestination(j)
        ? "相同视频已分配给这个账号"
        : blocked(j) === "scheduled"
          ? "这个账号已安排相同视频"
          : blocked(j) === "submitted"
            ? "这个账号已提交过相同视频"
            : blocked(j)
              ? "相同视频的上次提交还在等待核对"
              : !account(j.account)
                ? "请选择账号"
                : !choicesFor(account(j.account))[j.visibility]
                  ? "请选择可见范围"
                  : "";
const busy = () => !!s.busy || importing;
const nowWaiting = () =>
  s.prompt?.mode === "manual" ||
  s.message?.includes("请在 Chrome") ||
  s.message?.includes("需要你") ||
  s.message?.includes("征求");
const addAccount = () => !demo && !offline && s.chrome;
const fmtTime = (stamp) => String(stamp || "").slice(0, 16);
const duration = (t) =>
  t ? Math.floor(t / 60) + ":" + String(t % 60).padStart(2, "0") : "";
const filesize = (n) =>
  n < 102400
    ? Math.max(1, Math.round(n / 1024)) + " KB"
    : n >= 1073741824
      ? (n / 1073741824).toFixed(2) + " GB"
      : (n / 1048576).toFixed(1) + " MB";
const fileInfo = (j) =>
  [duration(j.duration), filesize(j.size)].filter(Boolean).join(" · ");
const accounts = () =>
  Object.fromEntries(s.accounts.map((a) => [a.id, "@" + a.handle]));
const avatar = (a) =>
  '<span aria-hidden="true" class="avatar c' +
  (s.accounts.indexOf(a) % 6) +
  '">' +
  esc(a.handle[0]?.toUpperCase()) +
  "</span>";
const nameOf = (j) => account(j.account)?.handle || j.handle || "";
const videoSrc = (j) =>
  j.asset ? "assets/" + j.asset + ".mp4" : "/m/" + mediaKey + "/video/" + j.id;
const poster = (j) =>
  j.asset ? "assets/" + j.asset + ".jpg" : "/m/" + mediaKey + "/thumb/" + j.id;
function toast(msg, bad = false) {
  clearTimeout(noticeTimer);
  if (!msg) return;
  if (dlg.open && bad) {
    const n = $("#dialogNote");
    n.hidden = false;
    n.textContent = msg;
    return;
  }
  const el = $("#toast");
  el.hidden = false;
  el.textContent = msg;
  el.className = bad ? "bad" : "";
  noticeTimer = setTimeout(
    () => {
      el.hidden = true;
    },
    bad ? 8000 : 3900,
  );
}
function fail(e) {
  toast(e?.message || "操作未完成，请检查本机服务。", true);
}
function btn(act, label, icon = "", style = "", disabled = false, id = "") {
  return (
    '<button type="button" data-act="' +
    act +
    '" data-id="' +
    esc(id) +
    '" class="' +
    style +
    '" ' +
    (disabled ? " disabled" : "") +
    ' title="' +
    esc(label) +
    '">' +
    (icon ? ico(icon) : "") +
    (style.includes("iconOnly")
      ? '<span class="sr">' + esc(label) + "</span>"
      : esc(label)) +
    "</button>"
  );
}
function link(href, label, style = "") {
  return (
    '<a class="action ' +
    style +
    '" href="' +
    esc(href) +
    '" target="_blank" rel="noopener noreferrer">' +
    esc(label) +
    "</a>"
  );
}
function select(field, id, choices, value, hint, disabled = false) {
  return (
    '<label class="select ' +
    (!value ? "blank" : "") +
    '"><select aria-label="' +
    esc(hint) +
    '" title="' +
    esc(choices[value] || hint) +
    '" data-field="' +
    field +
    '" data-id="' +
    esc(id) +
    '" ' +
    (disabled ? " disabled" : "") +
    '><option value="">' +
    esc(hint) +
    "</option>" +
    Object.entries(choices)
      .map(
        ([k, v]) =>
          "<option " +
          (k === value ? "selected" : "") +
          ' value="' +
          esc(k) +
          '">' +
          esc(v) +
          "</option>",
      )
      .join("") +
    "</select>" +
    ico("chevron") +
    "</label>"
  );
}
function thumb(j) {
  const alt = j.missing
    ? j.managed
      ? "视频副本已释放"
      : "原视频不可用"
    : "预览 " + j.name;
  return (
    '<button type="button" data-act="preview" title="' +
    esc(alt) +
    '" aria-label="' +
    esc(alt) +
    '" data-id="' +
    esc(j.id) +
    '" class="thumb" ' +
    (j.missing ? "disabled" : "") +
    '><img alt="" loading="lazy" src="' +
    poster(j) +
    '">' +
    (!j.missing ? ico("play") : "") +
    "</button>"
  );
}
function media(j) {
  return (
    '<div class="media">' +
    thumb(j) +
    '<div><b class="cut" title="' +
    esc(j.name) +
    '">' +
    esc(j.name) +
    "</b><small>" +
    esc(fileInfo(j)) +
    "</small></div></div>"
  );
}
function tag(j) {
  let t = j.status,
    label = labels[t];
  if (j.status === "submitted") {
    t = demo ? "sample" : j.postStatus || "submitted";
    label = labels[t] || "已提交";
  }
  if (j.status === "draft") {
    if (j.missing || blocked(j)) {
      t = "pending";
      label = "需处理";
    } else if (problem(j)) {
      label = "待设置";
    } else {
      t = "ready";
      label = "已就绪";
    }
  }
  if (s.active === j.id && s.prompt?.mode === "wait") {
    t = "working";
    label = "检查中";
  }
  if (s.active === j.id && nowWaiting()) {
    t = "pending";
    label = "等你处理";
  }
  if (j.status === "submitted" && j.note?.includes("请立即检查")) {
    label = "核对可见范围";
    t = "pending";
  }
  return '<span class="tag ' + esc(t) + '">' + esc(label) + "</span>";
}
function prior(j) {
  const steps = {
    tour: "已自动关闭编辑引导",
    wait: "自动等待平台检查",
    auto: "已按清单确认普通发布弹窗",
    manual: "已留给你在 Chrome 处理",
  };
  const actions = (j.promptActions || []).filter((a) =>
    Object.hasOwn(steps, a.mode),
  );
  if (!j.history?.length && !actions.length) return "";
  return (
    '<details class="prior" data-id="' +
    esc(j.id) +
    '"><summary>' +
    (actions.length ? "查看弹窗处理记录" : "查看之前的记录") +
    "</summary>" +
    actions
      .map((a) => "<p>" + esc(a.time) + " · " + steps[a.mode] + "</p>")
      .join("") +
    [...(j.history || [])]
      .reverse()
      .map(
        (e) =>
          "<p>" +
          esc(e.time) +
          " · " +
          esc(labels[e.status] || "任务") +
          (e.handle ? " · @" + esc(e.handle) : "") +
          "　" +
          esc(e.note) +
          "</p>",
      )
      .join("") +
    "</details>"
  );
}
function heading(title, sub, actions = "") {
  return (
    '<div class="title"><div><h1>' +
    esc(title) +
    "</h1><p>" +
    esc(sub) +
    '</p></div><div class="actions">' +
    actions +
    "</div></div>"
  );
}
function blankView(icon, title, sub, action) {
  return (
    '<div class="blank-view">' +
    ico(icon).replace('class="ic"', 'class="ic large"') +
    "<h2>" +
    esc(title) +
    "</h2><p>" +
    esc(sub) +
    "</p>" +
    action +
    "</div>"
  );
}
function banner(message, buttons = "", type = "") {
  return (
    '<div class="summary ' +
    type +
    '"><div class="flex">' +
    ico(type === "warning" ? "error" : type === "good" ? "check" : "info") +
    "<div>" +
    esc(message) +
    '</div></div><div class="actions">' +
    buttons +
    "</div></div>"
  );
}
function modal(title, html, footer, confirm, kind = "") {
  if (dlg.open) dlg.close();
  $("#toast").hidden = true;
  confirmFn = confirm;
  dlg.className = kind;
  dlg.innerHTML =
    '<header><h2 id="modal-title">' +
    esc(title) +
    "</h2>" +
    btn("close", "关闭", "x", "plain iconOnly") +
    "</header><article>" +
    html +
    '</article><div hidden id="dialogNote" role="alert" class="dialogNote"></div>' +
    (footer ? "<footer>" + footer + "</footer>" : "");
  dlg.showModal();
  dlg.querySelector("button")?.focus();
}
const doneBtn = () => btn("close", "知道了", "", "primary");
dlg.addEventListener("close", () => {
  if (dlg.open) return;
  preflight++;
  confirmFn = null;
  dlg.innerHTML = "";
});
dlg.addEventListener("click", (e) => {
  if (e.target !== dlg) return;
  const r = dlg.getBoundingClientRect();
  if (
    e.clientX < r.left ||
    e.clientX > r.right ||
    e.clientY < r.top ||
    e.clientY > r.bottom
  )
    dlg.close();
});
function envModal() {
  const status = offline ? "未连接" : !s.chrome ? "未找到 Chrome" : "本机可用";
  const intro = offline
    ? '<div class="alert">当前只可体验示例。请用启动脚本打开本地网址，才能导入文件和发布。</div>'
    : "";
  modal(
    "本机环境",
    intro +
      '<div class="detail-row"><b>ClipDeck 网页服务</b><span>' +
      esc(status) +
      "</span></div>" +
      '<div class="detail-row"><b>Google Chrome</b><span>' +
      (offline ? "等待检测" : s.chrome ? "已安装" : "请先安装") +
      "</span></div>" +
      "<h3>启动真实工作台</h3><p>从 GitHub Releases 下载对应系统的压缩包并完整解压。Mac 双击 Start ClipDeck.command，Windows 双击 Start ClipDeck.cmd。浏览器会打开本机地址，请保持启动窗口开启。</p>" +
      "<h3>文件和登录资料</h3><p>视频导入后会在本机保存工作副本。确认发布才会把视频上传到 TikTok。同一视频的所有任务均已提交或移除后，释放工作副本。原文件不变。</p>" +
      '<p>每个账号使用单独的 Chrome 窗口和登录资料。请不要将本机数据目录发给其他人。</p><p class="fine">ClipDeck 使用本地浏览器自动化，不接入第三方发布服务。TikTok 页面调整、登录验证及平台限制可能影响使用。</p>',
    (s.chrome ? "" : link("https://www.google.com/chrome/", "获取 Chrome")) +
      (offline && session
        ? btn("reload", "重新连接", "", "primary")
        : doneBtn()),
  );
}
function help() {
  modal(
    "使用 ClipDeck",
    "<h3>一组视频，一次核对</h3><p>拖入视频，给每一行选择发布账号和可见范围。勾选几行可以批量设置，或按账号顺序轮流分配。点击封面可预览，文案会自动保存。</p>" +
      "<h3>同一个视频发到多个账号</h3><p>点击账号旁的「多选」或工具栏的「多账号分发」，勾选目标账号。每个账号都会有一行，可单独修改文案和可见范围。批量可见范围只显示各账号共同支持的选项。</p>" +
      "<h3>怎么定时和错开发布</h3><p>勾选任务后点「定时与间隔」，也可直接点某行的时间。按本机时间开始上传，上一条核对完成后再算间隔。确认发布前不会启动。可关网页，请保持电脑唤醒并运行启动窗口。错过 2 分钟会退回队列，未开始的计划可取消。</p>" +
      "<h3>第一次连接 TikTok</h3><p>在专用 Chrome 窗口完成登录。若未自动返回，打开自己的个人主页。每个账号单独添加，建议先用一条“仅自己”视频试发。</p>" +
      "<h3>弹窗会自动处理吗？</h3><p>会关闭已识别的编辑引导，等待音乐和内容检查。核对清单时可关闭本批次的自动确认。开启后，只会确认设置相符的普通发布弹窗。</p>" +
      "<p>授权、版权声明、安全验证和陌生提示会留给你。点「查看 Chrome」阅读原文。Continue 可能代表同意并直接发布，请勿重复点击 Post。陌生弹窗的分类提示只在本机生成。</p>" +
      "<h3>结果怎么确认</h3><p>“已提交”表示收到平台回执。“审核中”的作品可能暂时只有自己可见。遇到“待核对”可以先点“查找回执”，或打开 Studio 查清结果。确认未提交再重试。</p>" +
      '<p class="fine">网页自动化存在平台限制。仅用于你有权管理的账号和内容。需要披露商业内容、AI 生成内容或其他特别设置时，请直接使用 TikTok Studio 发布。</p>',
    btn("environment", "本机环境", "monitor", "plain") +
      (!busy() && !demo ? btn("demo", "试用示例", "play", "") : "") +
      doneBtn(),
  );
}
function fan() {
  return (
    '<div class="fan" aria-hidden="true"><svg viewBox="0 0 275 166" fill="none"><path d="M31 10v17m-8-9h16m199-5v13m-7-6h14" stroke="#7fa0ed" stroke-width="3" stroke-linecap="round"/><circle cx="186" cy="5" r="4.5" fill="#ffaf6b"/><circle cx="7" cy="124" r="4" fill="#79d6bf"/><path d="m266 89 4 9 8 4-8 3-4 10-3-10-9-3 9-4Z" fill="#7695e6"/></svg>' +
    ["train", "fields", "sea"]
      .map(
        (n, i) =>
          '<i><img src="assets/' +
          n +
          '.jpg" alt="">' +
          (i === 2 ? "<em>" + ico("play") + "</em>" : "") +
          "</i>",
      )
      .join("") +
    "</div>"
  );
}
function empty() {
  const hint = offline
    ? "先体验完整流程，或打开本机服务开始发布"
    : "支持 MP4、MOV、M4V 和 WebM，可一次选择多个文件";
  return (
    '<div class="sheet empty-sheet"><section class="entry" id="emptyDrop">' +
    fan() +
    "<strong>" +
    (offline ? "先用示例体验批量发布" : "把视频拖到这里") +
    "</strong><p>" +
    hint +
    '</p><div class="actions">' +
    (offline
      ? btn("demo", "试用示例", "play", "primary", busy()) +
        btn("environment", "如何启动", "monitor")
      : btn("pick", "选择视频", "folder", "primary", busy()) +
        btn("demo", "试用示例", "play", "", busy())) +
    '</div></section><section class="quick">' +
    [
      ["film", "导入视频", "预览画面，编辑每条文案"],
      ["people", "分配账号", "逐条选择，或轮流分配"],
      ["send", "核对发布", "确认账号和谁能看到"],
    ]
      .map(
        ([ic, a, b]) =>
          "<div>" +
          ico(ic) +
          "<div><b>" +
          a +
          "</b><small>" +
          b +
          "</small></div></div>",
      )
      .join("") +
    '</section></div><div class="support">' +
    ico("shield") +
    "<span>文件和账号资料仅保存在本机，确认发布后才上传到 TikTok。</span></div>"
  );
}
function gridRow(j, estimates) {
  const a = account(j.account),
    disabled = busy() || !editable(j),
    chosen = selected.has(j.id);
  const issue =
    j.missing || blocked(j) || expired(j) || duplicateDestination(j)
      ? problem(j)
      : s.active === j.id && s.prompt
        ? ""
        : j.note;
  const value = editing.has(j.id) ? editing.get(j.id) : j.caption;
  const stateClass =
    s.active === j.id
      ? " current"
      : issue
        ? " flagged"
        : chosen
          ? " selected"
          : "";
  return (
    '<div class="row line' +
    stateClass +
    '" data-job="' +
    j.id +
    '">' +
    '<input aria-label="选择 ' +
    esc(j.name) +
    '" type="checkbox" data-field="checked" data-id="' +
    j.id +
    '" ' +
    (chosen ? "checked" : "") +
    (disabled ? " disabled" : "") +
    ">" +
    media(j) +
    '<div class="textarea"><textarea rows="2" autocomplete="off" maxlength="2200" aria-label="' +
    esc(j.name) +
    ' 的文案" placeholder="添加文案或标签" data-field="caption" data-id="' +
    j.id +
    '" ' +
    (disabled ? "disabled" : "") +
    ">" +
    esc(value) +
    '</textarea><span class="charCount">' +
    value.length +
    " / 2200</span></div>" +
    '<div class="who">' +
    (a ? avatar(a) : "") +
    (s.accounts.length
      ? select("account", j.id, accounts(), j.account, "选择账号", disabled)
      : select("account", j.id, {}, "", "待添加账号", true)) +
    (s.accounts.length > 1 && editable(j)
      ? btn("distribute", "多选", "", "plain multi", disabled, j.id)
      : "") +
    "</div>" +
    select(
      "visibility",
      j.id,
      choicesFor(a),
      j.visibility,
      "可见范围",
      disabled,
    ) +
    timeCell(j, disabled, estimates.get(j.id)) +
    tag(j) +
    btn("remove", "移除任务", "x", "plain iconOnly warn", disabled, j.id) +
    (issue
      ? '<div class="subline">' +
        ico(j.status === "failed" || blocked(j) ? "error" : "info") +
        "<span>" +
        esc(issue) +
        "</span>" +
        (j.missing
          ? btn("relink", "重新定位", "", "link", disabled, j.id)
          : blocked(j)
            ? btn("history", "查看记录", "", "link", disabled)
            : j.status === "failed" && a && a.issue
              ? btn("login", "检查登录", "", "link", disabled, a.id)
              : "") +
        "</div>"
      : "") +
    prior(j) +
    "</div>"
  );
}
function tools() {
  if (queue().length && queue().every((j) => j.status === "scheduled"))
    return (
      '<div class="flex">' +
      ico("clock") +
      "<strong>已确认的发布计划</strong></div><small>取消计划后可以修改任务</small>"
    );
  const d = busy() || !picked().length;
  return (
    '<div class="toolset"><strong>批量设置</strong>' +
    select(
      "bulkAccount",
      "",
      accounts(),
      "",
      "分配账号",
      d || !s.accounts.length,
    ) +
    btn("distribute", "多账号分发", "people", "soft", d || !s.accounts.length) +
    btn("round", "轮流分配", "rotate", "plain", d || s.accounts.length < 2) +
    select("bulkVisibility", "", sharedChoices(picked()), "", "可见范围", d) +
    btn("timing", "定时与间隔", "clock", "plain", d) +
    btn("suffix", "追加文案", "align", "plain", d) +
    '</div><div class="actions" id="removeSelected">' +
    (undo ? btn("undo", "撤销设置", "time", "plain", busy()) : "") +
    btn("removeBatch", "移除所选", "trash", "plain warn", d) +
    "</div>"
  );
}
function bar() {
  if (s.busy === "publish") {
    const jobs = s.batch.map(lookup).filter(Boolean);
    return (
      '<div class="flex">本批次 <b>' +
      jobs.length +
      " 条</b> 已提交 " +
      jobs.filter((j) => j.status === "submitted").length +
      " 条</div>" +
      btn("history", "查看记录", "time", "plain")
    );
  }
  if (queue().length && queue().every((j) => j.status === "scheduled"))
    return (
      '<div class="flex">已安排 <b>' +
      queue().length +
      " 条</b> · 可关闭本网页</div>" +
      btn("history", "查看记录", "time", "plain")
    );
  const list = picked(),
    miss = list.filter((j) => problem(j)),
    count = list.length;
  return (
    '<div class="flex"><span>已选 <b>' +
    count +
    "</b> / " +
    queue().filter(editable).length +
    " 条任务</span>" +
    (miss.length
      ? "<span>" +
        (s.accounts.length
          ? "还有 <b>" + miss.length + "</b> 条待设置"
          : "请先连接 TikTok 账号") +
        "</span>"
      : count
        ? "<span>涉及 <b>" +
          new Set(list.map((j) => j.account)).size +
          "</b> 个账号</span>"
        : "") +
    '<span id="doneTime" aria-live="polite"></span></div><div class="actions"><span class="hint">' +
    (demo ? "演练不会上传视频" : miss.length ? "" : "提交前可逐条核对") +
    "</span>" +
    (miss.length && !s.accounts.length
      ? btn("login", "添加发布账号", "plus", "primary launch", busy())
      : btn(
          "review",
          (miss.length
            ? "检查未就绪任务"
            : demo
              ? "模拟批量发布"
              : list.some((j) => j.publishAt)
                ? "核对发布计划"
                : "一键批量发布") +
            (count ? " (" + (miss.length || count) + ")" : ""),
          miss.length ? "check" : "send",
          "primary launch",
          !count || busy(),
        )) +
    "</div>"
  );
}
function batchBanner() {
  if (hideResult || !s.batch?.length || s.busy || importing) return "";
  const batch = s.batch.map(lookup).filter(Boolean);
  if (!batch.length || batch.some((j) => j.status === "scheduled")) return "";
  const n = (status) => batch.filter((j) => j.status === status).length,
    ok = n("submitted"),
    failed = n("failed"),
    unsure = n("uncertain"),
    draft = n("draft");
  const privacyIssue = batch.some((j) => j.note?.includes("请立即检查"));
  const message = privacyIssue
    ? "Studio 显示的可见范围大于预期，请立即到发布记录核对。"
    : demo
      ? "演练结束，模拟提交了 " + ok + " 条视频。没有上传或发布。"
      : "最近一批 · " +
        [
          "已提交 " + ok + " 条",
          failed ? "失败 " + failed + " 条" : "",
          draft ? "未提交 " + draft + " 条" : "",
          unsure ? "待核对 " + unsure + " 条" : "",
        ]
          .filter(Boolean)
          .join("，");
  const next = demo
    ? ""
    : unsure
      ? btn("showUnknown", "核对结果", "", "plain")
      : failed
        ? btn("selectFailed", "仅选失败项", "", "plain")
        : tab !== "history"
          ? btn("history", "查看记录", "", "plain")
          : "";
  return banner(
    message,
    next + btn("dismiss", "收起", "x", "plain iconOnly"),
    failed || unsure || draft || privacyIssue ? "warning" : "good",
  );
}
function queuePage() {
  const jobs = queue(),
    estimates = previewMap(),
    n = jobs.length,
    waiting = s.jobs.filter((j) => j.status === "uncertain").length;
  const a = demo
    ? ""
    : offline
      ? ""
      : btn("login", "添加账号", "plus", "", busy()) +
        (n ? btn("pick", "导入视频", "import", "primary", busy()) : "");
  const controls =
    !n && !s.accounts.length ? "" : s.accounts.length + " 个账号";
  const title = heading(
    "批量发布",
    n
      ? [
          sourceCount(jobs) + " 条视频",
          n !== sourceCount(jobs) ? n + " 次发布" : "",
          jobs.some((j) => j.status === "scheduled")
            ? jobs.filter((j) => j.status === "scheduled").length + " 条已安排"
            : "",
          jobs.some(editable)
            ? jobs.filter((j) => !problem(j) && editable(j)).length +
              " 条已就绪"
            : "",
          controls,
        ]
          .filter(Boolean)
          .join("　·　")
      : "为不同视频分配 TikTok 账号，核对后一次发布。",
    a,
  );
  const reminders = waiting
    ? banner(
        "还有 " + waiting + " 条提交结果待核对，先查清再决定是否重试。",
        btn("showUnknown", "核对结果", "", "plain"),
        "warning",
      )
    : "";
  if (!n)
    return (
      title +
      reminders +
      (demo
        ? '<section class="sheet">' +
          blankView(
            "check",
            "当前示例已完成",
            "没有向 TikTok 发送视频。",
            btn("resetDemo", "重新演练", "refresh", "primary"),
          ) +
          "</section>"
        : empty())
    );
  return (
    title +
    reminders +
    planSummary() +
    '<section class="sheet queue"><div id="tools">' +
    tools() +
    '</div><div id="scroller" class="scroll">' +
    '<div class="row labels"><input aria-label="全选" type="checkbox" id="all" data-field="all" ' +
    (busy() || !jobs.some(editable) ? "disabled" : "") +
    '><span>视频文件</span><span>发布文案</span><span>发布账号</span><span>可见范围</span><span title="预计最早开始上传时间">预计开始</span><span>状态</span><span></span></div>' +
    jobs.map((j) => gridRow(j, estimates)).join("") +
    '</div><footer id="bar" class="bar">' +
    bar() +
    "</footer></section>"
  );
}
function accountsPage() {
  const list = s.accounts
    .map((a) => {
      const n = queue().filter((j) => j.account === a.id).length;
      return (
        '<div class="accountRow"><div class="flex">' +
        avatar(a) +
        "<b>@" +
        esc(a.handle) +
        "</b></div>" +
        '<div class="statuscol">' +
        "<small>" +
        esc(audienceNote(a)) +
        "</small>" +
        (demo
          ? '<span class="tag sample">示例账号</span>'
          : (a.issue
              ? '<span class="tag pending">需检查登录</span>'
              : "<span>已连接</span>") +
            "<small>上次核对　" +
            esc(fmtTime(a.time)) +
            "</small>") +
        "</div>" +
        '<div class="taskcount">' +
        (n
          ? btn("selectAccount", n + " 条任务", "", "link", busy(), a.id)
          : "<small>暂无任务</small>") +
        "</div>" +
        '<div class="actions">' +
        (demo
          ? ""
          : btn("studio", "打开 Studio", "", "", busy(), a.id) +
            btn("login", "检查登录", "refresh", "", busy(), a.id) +
            btn(
              "forget",
              "移除登录资料",
              "trash",
              "plain iconOnly warn",
              busy(),
              a.id,
            )) +
        "</div>" +
        (a.issue ? '<div class="subline">' + esc(a.issue) + "</div>" : "") +
        "</div>"
      );
    })
    .join("");
  return (
    heading(
      "账号管理",
      demo
        ? "两个示例账号仅用于本次演练。"
        : "每个账号使用独立的 Chrome 登录资料，不影响日常浏览。",
      demo
        ? btn("queue", "返回工作台", "grid")
        : (s.accounts.length > 1
            ? btn("checkAccounts", "检查全部", "refresh", "", busy())
            : "") +
            (s.accounts.length
              ? btn("login", "添加账号", "plus", "primary", busy())
              : ""),
    ) +
    '<section class="sheet">' +
    (list ||
      blankView(
        "people",
        "连接第一个 TikTok 账号",
        "在弹出的 Chrome 窗口里登录。识别到用户名后，会自动返回这里。",
        btn("login", "打开登录窗口", "plus", "primary", busy()),
      )) +
    "</section>" +
    (!demo && s.accounts.length
      ? '<p class="support">' +
        ico("shield") +
        "发布前会重新核对当前登录账号，发现不一致时自动停止。</p>"
      : "")
  );
}
function historyRows() {
  const q = search.trim().toLowerCase();
  const jobs = records()
    .filter(
      (j) =>
        (filter === "all" || j.status === filter) &&
        (!q ||
          [j.name, "@" + j.handle, j.caption].some((t) =>
            t?.toLowerCase().includes(q),
          )),
    )
    .sort((a, b) => b.time.localeCompare(a.time));
  if (!jobs.length)
    return blankView(
      "search",
      "没有找到相关记录",
      "试试其他关键词或状态。",
      btn("clearFilters", "清除筛选", "", "soft"),
    );
  return jobs
    .map((j) => {
      const a = account(j.account),
        done = j.status === "submitted",
        need = j.status === "uncertain",
        failed = j.status === "failed";
      const url =
        typeof j.url === "string" &&
        /^https:\/\/www\.tiktok\.com\/@[\w.%_-]+\/video\/\d{13,22}$/.test(j.url)
          ? j.url
          : "";
      const details = demo
        ? ""
        : (url
            ? link(url, "查看作品", "small") +
              btn("copy", "复制链接", "copy", "plain iconOnly", false, j.id)
            : "") +
          (failed
            ? btn("selectOne", "返回队列", "", "", busy(), j.id)
            : (a
                ? (url || j.canMatch
                    ? btn(
                        "receipt",
                        url ? "刷新状态" : need ? "查找回执" : "查找作品",
                        "refresh",
                        "plain",
                        busy(),
                        j.id,
                      )
                    : "") +
                  btn("studio", "打开 Studio", "", "plain", busy(), j.account)
                : "") +
              (need
                ? btn("resolve", "核对结果", "", "primary", busy(), j.id)
                : ""));
      return (
        '<div class="record" data-record="' +
        j.id +
        '">' +
        '<div class="record-file">' +
        media(j) +
        (j.caption
          ? '<button data-act="captionInfo" data-id="' +
            esc(j.id) +
            '" class="plain link historyCaption cut" title="' +
            esc(j.caption) +
            '">' +
            esc(j.caption) +
            "</button>"
          : "") +
        "</div>" +
        "<div><b>@" +
        esc(j.handle) +
        "</b><small>设置为" +
        esc(privacy[j.visibility] || "未指定") +
        " · " +
        esc(fmtTime(j.time)) +
        "</small>" +
        (j.startedAt && (j.publishAt || j.interval)
          ? "<small>实际开始 " +
            esc(localTime(Math.floor(j.startedAt), true)) +
            "</small>"
          : "") +
        (j.committedAt
          ? "<small>提交操作 " +
            esc(inputDate(Math.floor(j.committedAt)).slice(11)) +
            "</small>"
          : "") +
        "</div>" +
        "<div>" +
        tag(j) +
        "<small>" +
        esc(j.note) +
        "</small>" +
        (done && j.checked
          ? "<small>核对于 " + esc(fmtTime(j.checked)) + "</small>"
          : "") +
        "</div>" +
        '<div class="actions">' +
        details +
        "</div>" +
        prior(j) +
        "</div>"
      );
    })
    .join("");
}
function historyPage() {
  const list = records();
  const head = heading(
    "发布记录",
    demo
      ? "演练记录会在退出示例时清空。"
      : "在这里核对平台回执、审核状态和作品链接。",
    (demo && !queue().length ? "" : btn("queue", "返回工作台", "grid")) +
      (demo ? "" : btn("pick", "导入视频", "import", "primary", busy())),
  );
  if (!list.length)
    return (
      head +
      '<section class="sheet">' +
      blankView(
        "time",
        "暂无发布记录",
        "完成发布或遇到需要处理的任务时，记录会出现在这里。",
        btn("queue", "前往工作台", "grid", "primary"),
      ) +
      "</section>"
    );
  const options = {
    all: "全部",
    submitted: demo ? "已演练" : "已提交",
    uncertain: "待核对",
    failed: "失败",
  };
  return (
    head +
    '<section class="sheet"><div class="filters"><div class="switches">' +
    Object.entries(options)
      .map(([k, v]) =>
        btn(
          "filter",
          v +
            " " +
            (k === "all"
              ? list.length
              : list.filter((j) => j.status === k).length),
          "",
          "plain" + (filter === k ? " active" : ""),
          false,
          k,
        ),
      )
      .join("") +
    "</div>" +
    '<label class="search">' +
    ico("search") +
    '<input type="search" id="search" placeholder="文件名、账号或文案" aria-label="搜索发布记录" value="' +
    esc(search) +
    '"></label></div><div id="records">' +
    historyRows() +
    "</div></section>"
  );
}
function timeLeft(until) {
  const t = Math.max(0, Math.ceil(until - Date.now() / 1000));
  return t
    ? "还可等待 " + Math.floor(t / 60) + " 分 " + (t % 60) + " 秒"
    : "正在核对结果";
}
function promptNote(info) {
  if (!info) return "";
  const label = {
    tour: "已关闭引导",
    wait: "自动等待",
    manual: "需要你处理",
    auto: "已自动确认",
  }[info.mode];
  if (!label) return "";
  return (
    '<div class="prompt-note"><div class="prompt-status">' +
    ico(
      ["auto", "tour"].includes(info.mode)
        ? "check"
        : info.mode === "manual"
          ? "shield"
          : "time",
    ) +
    "<b>" +
    label +
    "</b>" +
    (info.suggestion
      ? "<span>本机判断 · " + esc(info.suggestion) + "</span>"
      : "") +
    (info.until
      ? '<span id="promptTime" aria-live="off">' +
        timeLeft(info.until) +
        "</span>"
      : "") +
    "</div>" +
    (info.excerpt
      ? '<div class="prompt-quote"><span>TikTok 提示</span><bdi dir="auto">' +
        esc(info.excerpt) +
        "</bdi></div>"
      : "") +
    "</div>"
  );
}
function runBanner() {
  const prog = $("#progress"),
    mode = importing ? "import" : s.busy;
  prog.hidden = !mode;
  if (!mode) {
    prog.textContent = "";
    return;
  }
  const isPost = mode === "publish",
    attention = !importing && nowWaiting(),
    j = isPost && lookup(s.active);
  const message = importing ? localStep : s.message || "正在准备…";
  const title = isPost
    ? "第 " +
      Math.max(1, s.batch.indexOf(s.active) + 1) +
      " / " +
      s.batch.length +
      " 条" +
      (j ? "　" + j.name + " · @" + nameOf(j) : "")
    : {
        login: "连接 TikTok 账号",
        import: "导入到本机",
        studio: "查看 Studio",
        check: "检查账号",
        receipt: "核对作品状态",
      }[mode] || "处理中";
  const step =
    s.prompt && j
      ? j.status === "committed"
        ? 3
        : 2
      : /核对新作品|回执|作品链接|查找这条/.test(message)
        ? 4
        : /发布按钮|提交中|点击发布|发布，|授权|人脸|版权提示|安全验证/.test(
              message,
            )
          ? 3
          : /文案|可见范围|再次核对|音乐和内容检查/.test(message)
            ? 2
            : /上传|处理视频/.test(message)
              ? 1
              : 0;
  const cleaned = message.replace(/^\d+\/\d+ · @[^·]+ · /, "");
  prog.innerHTML =
    '<div class="running ' +
    (attention ? "attention" : "") +
    '"><div class="run-head"><div class="topic"><div class="flex">' +
    (attention ? ico("error") : '<i class="spinner"></i>') +
    "<b>" +
    esc(title) +
    "</b></div><p>" +
    esc(cleaned) +
    (s.prompt
      ? "</p>" + promptNote(s.prompt) + "</div>"
      : ' <span id="elapsed" aria-live="off"></span></p></div>') +
    '<div class="run-actions">' +
    (demo || importing
      ? ""
      : btn(
          "focus",
          "查看 Chrome",
          "monitor",
          attention ? "primary" : "",
          s.stopping,
        )) +
    btn(
      "stop",
      s.stopping
        ? "停止中"
        : mode === "studio"
          ? "关闭 Studio"
          : isPost
            ? "停止批次"
            : "取消",
      "",
      "",
      s.stopping,
    ) +
    "</div></div>" +
    (isPost
      ? '<div class="legend">' +
        ["核对账号", "上传视频", "检查设置", "提交发布", "核对结果"]
          .map(
            (x, i) =>
              '<span class="' +
              (step > i ? "pass" : step === i ? "here" : "") +
              '">' +
              x +
              "</span>",
          )
          .join("") +
        "</div>"
      : "") +
    "</div>";
}
function refresh() {
  if (!$("#all")) return;
  const total = queue().filter(editable).length,
    n = picked().length;
  $("#all").checked = total > 0 && n === total;
  $("#all").indeterminate = n > 0 && n < total;
  $("#tools").innerHTML = tools();
  $("#bar").innerHTML = bar();
  const estimates = previewMap();
  for (const box of all(".line input[type=checkbox]")) {
    box.checked = selected.has(box.dataset.id);
    const row = box.closest(".line");
    row.classList.toggle("selected", box.checked);
    const job = lookup(box.dataset.id);
    if (job && editable(job))
      row.querySelector(".timecell").outerHTML = timeCell(
        job,
        busy(),
        estimates.get(job.id),
      );
  }
}
function render() {
  const oldFocus = document.activeElement;
  const focused =
    oldFocus?.dataset?.field === "caption"
      ? [
          oldFocus.dataset.id,
          oldFocus.value,
          oldFocus.selectionStart,
          oldFocus.selectionEnd,
          oldFocus.scrollTop,
        ]
      : null;
  if (composing && focused) {
    renderLater = true;
    return;
  }
  const openRows = new Set(all("details.prior[open]").map((x) => x.dataset.id));
  const attention = s.jobs.filter((j) => j.status === "uncertain").length;
  $("#tabs").innerHTML = tabs
    .map(([k, ic, label]) => {
      const n =
        k === "accounts"
          ? s.accounts.length
          : k === "history"
            ? attention
            : queue().length;
      return (
        '<button class="navitem reset ' +
        (k === tab ? "active" : "") +
        '" data-act="' +
        k +
        '" ' +
        (k === tab ? 'aria-current="page"' : "") +
        ">" +
        ico(ic) +
        label +
        (n
          ? '<span class="count ' +
            (k === "history" ? "attention" : "") +
            '">' +
            n +
            "</span>"
          : "") +
        "</button>"
      );
    })
    .join("");
  document.title =
    (demo
      ? "示例演练"
      : nowWaiting()
        ? "请在 Chrome 处理"
        : s.busy === "publish"
          ? "发布中"
          : tabs.find(([name]) => name === tab)[2]) + " · ClipDeck";
  const status = demo
    ? "示例演练"
    : offline
      ? "服务未连接"
      : !s.chrome
        ? "缺少 Chrome"
        : "本机就绪";
  $("#env").innerHTML = "<i></i>" + status;
  $("#env").classList.toggle("warning", !demo && (offline || !s.chrome));
  $("#env").title = demo ? "演练环境，不会上传" : "查看本机环境";
  const strip = $("#demoStrip");
  strip.hidden = !demo;
  strip.innerHTML = demo
    ? '<div class="flex">' +
      ico("sparkle") +
      '<b>示例演练</b><span>使用虚拟账号，不会上传或发布。</span></div><div class="actions">' +
      btn("resetDemo", "重置", "refresh", "plain", busy()) +
      btn("exitDemo", "退出演练", "", "", busy()) +
      "</div>"
    : "";
  runBanner();
  let alerts = "";
  if (offline && !demo)
    alerts += banner(
      session
        ? "无法连接本机服务。重新启动后刷新即可找回任务。"
        : "你打开了网页文件。要使用真实账号，请先启动本机服务。",
      btn(
        session ? "reload" : "environment",
        session ? "重新连接" : "启动说明",
        "",
        "plain",
      ),
      "warning",
    );
  else if (!s.chrome && !demo)
    alerts += banner(
      "未找到 Google Chrome。可以先整理视频，安装后再添加账号。",
      btn("environment", "查看环境", "", "plain"),
      "warning",
    );
  if (tab !== "accounts") alerts += batchBanner();
  root.innerHTML =
    alerts +
    (tab === "queue"
      ? queuePage()
      : tab === "accounts"
        ? accountsPage()
        : historyPage());
  refresh();
  for (const det of all("details.prior"))
    if (openRows.has(det.dataset.id)) det.open = true;
  if (focused) {
    const el = $('textarea[data-id="' + focused[0] + '"]');
    if (el && !el.disabled) {
      el.value = focused[1];
      el.focus({ preventScroll: true });
      el.setSelectionRange(focused[2], focused[3]);
      el.scrollTop = focused[4];
    }
  }
}
/* Requests are same-origin only. Commands never accept local file paths. */
let composing = false,
  importStop = false,
  dialogPending = false;
async function api(path, body, more = {}) {
  if (!session) throw Error("请先用启动脚本打开本机工作台。");
  const number = ++requestId;
  let response;
  try {
    response = await fetch("/api/" + path, {
      method: body ? "POST" : "GET",
      cache: "no-store",
      redirect: "error",
      credentials: "omit",
      headers: {
        "X-ClipDeck": session,
        ...(body
          ? {
              "Content-Type":
                body instanceof Blob
                  ? "application/octet-stream"
                  : "application/json",
            }
          : {}),
        ...more,
      },
      body: body
        ? body instanceof Blob
          ? body
          : JSON.stringify(body)
        : undefined,
    });
  } catch {
    throw Error("本机服务未响应。请检查启动窗口，不要重复提交。");
  }
  if (response.status === 403)
    throw Error("本机服务已重启，请刷新网页重新连接。");
  const out = await response.json();
  if (!response.ok || out.error) throw Error(out.error || "操作暂未完成。");
  if (out.state && out.state.version >= live.version && number >= lastStateId) {
    lastStateId = number;
    receive(out.state);
  }
  return out;
}
function receive(next) {
  const old = live;
  live = next;
  offline = false;
  attempts = 0;
  if (demo) return;
  s = live;
  const oldMap = new Map(old.jobs.map((j) => [j.id, j.status]));
  if (undo && undo.rev !== s.revision) undo = null;
  for (const j of s.jobs) {
    if (
      editable(j) &&
      (!oldMap.has(j.id) || !["failed", "draft"].includes(oldMap.get(j.id)))
    )
      selected.add(j.id);
    if (!editable(j)) selected.delete(j.id);
  }
  if (s.feedback !== lastSeen) {
    lastSeen = s.feedback;
    if (!first && s.notice && !s.busy) toast(s.notice);
  }
  if (first) {
    if (!queue().length && records().length) tab = "history";
    first = false;
  }
  if (old.busy === "publish" && !s.busy) {
    hideResult = false;
    search = "";
    filter = "all";
    if (
      !queue().length ||
      s.batch.some((id) => lookup(id)?.status === "uncertain")
    )
      tab = "history";
    window.scrollTo({ top: 0 });
  }
  if (
    old.busy === "login" &&
    !s.busy &&
    s.accounts.length > old.accounts.length &&
    tab === "queue" &&
    queue().length
  ) {
    toast("已连接 @" + s.accounts.at(-1).handle + "。现在可以选择发布账号。");
  }
  if (
    old.active !== s.active &&
    s.busy === "publish" &&
    s.active &&
    tab === "queue"
  ) {
    render();
    reveal(s.active);
    return;
  }
  if (
    inlineCaptionSave &&
    !s.busy &&
    s.jobs.length === old.jobs.length &&
    s.jobs.every(
      (j, i) =>
        j.status === old.jobs[i].status &&
        j.account === old.jobs[i].account &&
        j.visibility === old.jobs[i].visibility,
    ) &&
    s.accounts.length === old.accounts.length
  )
    return;
  render();
}
async function poll(force = false) {
  if (!session || demo || (!force && importing)) return;
  try {
    const result = await api(
      "state",
      null,
      force || offline ? {} : { "X-Clip-Version": String(live.version) },
    );
    if (!result.state && offline) {
      await poll(true);
      return;
    }
    attempts = 0;
  } catch (e) {
    if (++attempts >= 2 || first) {
      offline = true;
      if (!demo) render();
    }
  }
}
async function loop() {
  await poll();
  setTimeout(loop, live.busy ? 450 : document.hidden ? 3800 : 1900);
}
let inlineCaptionSave = false;
function send(op, fields = {}) {
  const target = demo;
  const run = async () => {
    if (target !== demo) throw Error("当前工作区已切换，请重新操作。");
    if (demo) {
      if (op === "stop") {
        s.stopping = true;
        render();
        return;
      }
      if (op === "publish") {
        hideResult = false;
        selected.clear();
        const model = s;
        void demoRun(model, fields.ids, () => {
          if (!demo || s !== model) return;
          if (!model.busy) {
            for (const item of queue()) selected.add(item.id);
            filter = "all";
            search = "";
            if (!queue().length) tab = "history";
          }
          render();
        });
        render();
        return;
      }
      demoEdit(s, { op, ...fields });
      render();
      return;
    }
    if (offline) throw Error("请先启动本机工作台。");
    inlineCaptionSave =
      op === "edit" && Object.hasOwn(fields.changes, "caption");
    try {
      return await api("action", { op, revision: live.revision, ...fields });
    } catch (e) {
      await poll(true);
      throw e;
    } finally {
      inlineCaptionSave = false;
    }
  };
  const task = mutation.then(run);
  mutation = task.catch(() => {});
  return task;
}
async function setRows(list, rows, canUndo = true) {
  rows = rows.map((row, i) => {
    if (
      row.account &&
      !Object.hasOwn(row, "visibility") &&
      !choicesFor(account(row.account))[list[i].visibility]
    )
      return { ...row, visibility: "" };
    return row;
  });
  const before = list.map((j, i) =>
    Object.fromEntries(
      Object.keys(rows[i]).map((k) => [
        k,
        j[k] ?? (["publishAt", "interval"].includes(k) ? 0 : ""),
      ]),
    ),
  );
  const ids = list.map((j) => j.id);
  undo = null;
  await send("assign", { ids, rows });
  if (canUndo && ids.length > 0) {
    undo = { ids, before, rev: s.revision };
    refresh();
  }
}
function navigate(name) {
  tab = name;
  filter = "all";
  search = "";
  render();
  window.scrollTo({ top: 0 });
}
function startDemo() {
  if (busy() || dialogPending) return;
  if (!demo)
    viewBeforeDemo = { selected: new Set(selected), tab, undo, hideResult };
  demo = true;
  undo = null;
  hideResult = false;
  s = exampleWorkspace();
  selected = new Set(s.jobs.map((j) => j.id));
  navigate("queue");
}
function exitDemo() {
  if (!demo || busy() || dialogPending) return;
  demo = false;
  s = live;
  selected = viewBeforeDemo.selected;
  undo = viewBeforeDemo.undo;
  hideResult = viewBeforeDemo.hideResult;
  navigate(viewBeforeDemo.tab);
  void poll(true);
}
function reveal(id) {
  requestAnimationFrame(() => {
    const el = $('[data-job="' + id + '"]');
    if (!el) return;
    const rect = el.getBoundingClientRect();
    if (rect.top < 52 || rect.bottom > innerHeight - 95)
      el.scrollIntoView({ block: "center", behavior: "instant" });
    el.classList.add("activeFocus");
  });
}
function locate(list = picked()) {
  const item = list.find((j) => problem(j));
  if (!item) return;
  if (expired(item)) return showTiming(list.filter(expired));
  if (item.missing) {
    pick(item.id);
    return;
  }
  if (blocked(item)) {
    toast(problem(item) + "，请更换账号或核对发布记录。", true);
  } else if (!s.accounts.length) {
    toast("请先添加账号。", true);
    $("button[data-act=login]")?.focus();
    return;
  } else toast("「" + item.name + "」" + problem(item) + "。", true);
  const el = $(
    'select[data-field="' +
      (!item.account || blocked(item) || duplicateDestination(item)
        ? "account"
        : "visibility") +
      '"][data-id="' +
      item.id +
      '"]',
  );
  el?.focus();
  el?.classList.add("invalid");
  reveal(item.id);
}
function openPreview(j) {
  if (!j || j.missing) return;
  const link = videoSrc(j);
  modal(
    "预览视频",
    '<video controls playsinline preload="metadata" poster="' +
      poster(j) +
      '" src="' +
      link +
      '"></video><div class="video-meta"><b>' +
      esc(j.name) +
      "</b><small>" +
      esc(
        [j.width && j.height ? j.width + " × " + j.height : "", fileInfo(j)]
          .filter(Boolean)
          .join(" · "),
      ) +
      "</small></div>" +
      '<p class="caption">' +
      esc(j.caption || "无文案") +
      '</p><div class="detail-row"><b>' +
      esc(nameOf(j) ? "@" + nameOf(j) : "未分配") +
      "</b><span>" +
      esc(privacy[j.visibility] || "未设置可见范围") +
      "</span></div>",
    btn("close", "关闭预览"),
    null,
    "preview",
  );
  const video = dlg.querySelector("video");
  video.addEventListener("error", () => {
    if (dlg.open) toast("当前浏览器无法播放这条视频。请核对原文件格式。", true);
  });
  video.play().catch(() => {});
}
function showRound(list) {
  if (!list.length || s.accounts.length < 2) return;
  const choices = s.accounts
    .map(
      (a) =>
        '<label><input type="checkbox" data-field="roundMember" checked value="' +
        a.id +
        '">@' +
        esc(a.handle) +
        "</label>",
    )
    .join("");
  modal(
    "轮流分配账号",
    "<p>选出参与的账号，按下方顺序循环分配。只会更改选中的 " +
      list.length +
      ' 条任务。</p><div class="accountpick">' +
      choices +
      '</div><div id="pairs"></div>',
    btn("close", "取消") + btn("confirm", "应用分配", "check", "primary"),
    async (_text, options) => {
      if (!options.length) return;
      await setRows(
        list,
        list.map((_, i) => ({ account: options[i % options.length] })),
      );
    },
  );
  const refreshRound = () => {
    const options = all("[data-field=roundMember]:checked", dlg).map((el) =>
      account(el.value),
    );
    dlg.querySelector("[data-act=confirm]").disabled = !options.length;
    $("#pairs").innerHTML = options.length
      ? list
          .map(
            (j, i) =>
              '<div class="pair"><span class="cut" title="' +
              esc(j.name) +
              '">' +
              esc(j.name) +
              "</span><b>@" +
              esc(options[i % options.length].handle) +
              "</b></div>",
          )
          .join("")
      : "<p>请至少选择一个账号。</p>";
  };
  dlg.querySelector(".accountpick").addEventListener("change", refreshRound);
  refreshRound();
}
function suffix(list) {
  const add = () => ($("#appendText")?.value || "").trim();
  const combine = (j) => [j.caption.trimEnd(), add()].filter(Boolean).join(" ");
  const prev = () => {
    const text = add(),
      long = list.find((j) => combine(j).length > 2200);
    dlg.querySelector("[data-act=confirm]").disabled = !text || !!long;
    $("#suffixPreview").textContent = long
      ? "「" + long.name + "」添加后超过 2200 字，请缩短文案。"
      : "首条预览　" + combine(list[0]);
  };
  modal(
    "给 " + list.length + " 条视频追加文案",
    '<p>保留每条原文案，在末尾追加相同的文字或标签。</p><textarea rows="3" id="appendText" aria-label="追加文案" placeholder="例如 #旅行日记 #周末出游" maxlength="2200"></textarea><p class="fine" id="suffixPreview"></p>',
    btn("close", "取消") + btn("confirm", "应用到所选", "", "primary", true),
    async (text) => {
      await setRows(
        list,
        list.map((j) => ({
          caption: [j.caption.trimEnd(), text].filter(Boolean).join(" "),
        })),
      );
    },
  );
  $("#appendText").addEventListener("input", prev);
  $("#appendText").focus();
  prev();
}
async function review(list = picked()) {
  if (!list.length || busy() || dialogPending) return;
  if (list.some((j) => problem(j))) {
    locate(list);
    return;
  }
  if (!demo && (offline || !s.chrome)) {
    envModal();
    return;
  }
  list = ordered(list);
  const timed = list.some((j) => j.publishAt || j.interval);
  const scheduled = list.some((j) => j.publishAt);
  const times = planTimes(list);
  const manifest = list.map(
    ({ id, name, caption, visibility, account: a, publishAt, interval }) => ({
      ...(publishAt ? { publishAt } : {}),
      ...(interval ? { interval } : {}),
      id,
      name,
      caption,
      visibility,
      account: a,
      handle: account(a).handle,
    }),
  );
  const ids = manifest.map((j) => j.id),
    size = new Set(manifest.map((j) => j.account)).size,
    pub = list.filter((j) => j.visibility === "everyone").length;
  const text = demo
    ? "示例演练会快进等待时间，不会启动 Chrome 或真实发布。"
    : (timed
        ? "计划时间为最早开始上传时间。前一条核对结束后再算间隔。可关闭网页，请保持电脑唤醒并运行启动窗口。超过 2 分钟未启动将取消余下计划。"
        : "确认后依次上传。") +
      "评论等设置沿用 Studio 当前选项。请勿切换账号或重复点发布。";
  const version = s.revision;
  const markup =
    "<p>共 <b>" +
    sourceCount(list) +
    " 条视频</b>，分配到 <b>" +
    size +
    " 个账号</b>，共 <b>" +
    list.length +
    " 次发布</b>。其中 <b>" +
    pub +
    " 条</b>设为所有人可见。</p>" +
    (timed
      ? '<p class="fine">预计最早开始时间 · ' +
        esc(Intl.DateTimeFormat().resolvedOptions().timeZone) +
        "</p>"
      : "") +
    list
      .map(
        (j, i) =>
          '<div class="review"><div class="thumb"><img alt="" src="' +
          poster(j) +
          '"></div><div><b>' +
          esc(j.name) +
          "</b><small>" +
          esc(j.caption || "无文案") +
          "</small>" +
          (timed
            ? '<small class="review-time">' +
              esc(
                i === 0 && !j.publishAt
                  ? "确认后立即"
                  : localTime(times[i].stamp, true),
              ) +
              (times[i].gap ? " · 至少间隔 " + gapLabel(times[i].gap) : "") +
              "</small>"
            : "") +
          '</div><div class="review-account">' +
          avatar(account(j.account)) +
          "<b>@" +
          esc(nameOf(j)) +
          '</b></div><span class="tag ' +
          j.visibility +
          '">' +
          privacy[j.visibility] +
          "</span></div>",
      )
      .join("") +
    '<div id="checkResult"><p class="fine">正在核对文件和重复任务…</p></div>' +
    (demo
      ? ""
      : '<label class="confirm-option"><input type="checkbox" checked id="autoConfirm" aria-describedby="confirmScope"><span>自动确认本批次的常规发布弹窗<small id="confirmScope">仅限与清单一致的发布。版权声明、授权和安全验证仍由你处理。</small></span></label>') +
    '<p class="fine">' +
    text +
    "</p>";
  modal(
    demo ? "核对演练清单" : scheduled ? "核对发布计划" : "确认批量发布",
    markup,
    btn("close", "返回修改") +
      btn(
        "confirm",
        demo
          ? "开始演练"
          : (scheduled ? "确认安排 " : "确认发布 ") + list.length + " 条",
        "send",
        "primary",
        true,
      ),
    async (_text, _options, autoConfirm) => {
      if (s.revision !== version || busy()) {
        throw Error("任务已变化，请重新核对。");
      }
      hideResult = false;
      undo = null;
      await send("publish", { ids, review: manifest, autoConfirm });
      window.scrollTo({ top: 0 });
    },
    "confirm",
  );
  const ticket = ++preflight;
  try {
    const result = demo
      ? { issues: {}, revision: s.revision, chrome: true }
      : await api("preflight", { ids });
    if (!dlg.open || ticket !== preflight || !$("#checkResult")) return;
    const issue = Object.entries(result.issues);
    if (
      issue.length ||
      version !== s.revision ||
      version !== result.revision ||
      !result.chrome
    ) {
      const msg = !result.chrome
        ? "未找到 Chrome。请安装后再试。"
        : issue.length
          ? issue
              .map(
                ([id, why]) => "「" + (lookup(id)?.name || "视频") + "」" + why,
              )
              .join("　")
          : "任务发生变化，请重新核对。";
      $("#checkResult").innerHTML =
        '<div class="flex warnText">' +
        ico("error") +
        "<span>" +
        esc(msg) +
        "</span></div>";
      return;
    }
    $("#checkResult").innerHTML =
      '<div class="flex">' +
      ico("check") +
      (demo
        ? "示例任务可以开始演练"
        : "文件与重复项检查通过，上传前会再核对登录账号。") +
      "</div>";
    dlg.querySelector("[data-act=confirm]").disabled = false;
  } catch (e) {
    if (dlg.open && ticket === preflight) toast(e.message, true);
  }
}
function pick(replace = "") {
  if (demo || busy()) return;
  if (offline) {
    envModal();
    return;
  }
  relink = replace;
  $("#files").value = "";
  $("#files").multiple = !replace;
  $("#files").click();
}
async function readVideo(file) {
  if (!/\.(mp4|mov|webm|m4v)$/i.test(file.name))
    throw Error("暂不支持此格式。");
  if (!file.size || file.size > 4 * 1024 ** 3)
    throw Error("文件为空或超过本机单条 4 GB 限制。");
  const video = document.createElement("video"),
    url = URL.createObjectURL(file);
  video.muted = true;
  video.playsInline = true;
  video.preload = "auto";
  video.src = url;
  async function waitFor(event) {
    return new Promise((resolve, reject) => {
      const id = setTimeout(() => finish(false), 17000);
      const done = () => finish(true),
        err = () => finish(false);
      function finish(ok) {
        clearTimeout(id);
        video.removeEventListener(event, done);
        video.removeEventListener("error", err);
        ok
          ? resolve()
          : reject(Error("浏览器无法读取视频轨道。请尝试 H.264 编码的 MP4。"));
      }
      video.addEventListener(event, done);
      video.addEventListener("error", err);
    });
  }
  try {
    if (video.readyState < 2) await waitFor("loadeddata");
    const duration = Math.max(1, Math.round(video.duration)),
      width = video.videoWidth,
      height = video.videoHeight;
    if (!Number.isFinite(duration) || !width || !height)
      throw Error("找不到视频画面。");
    if (video.duration > 0.3) {
      const seek = waitFor("seeked");
      video.currentTime = Math.min(1, video.duration * 0.13);
      await seek;
    }
    const canvas = document.createElement("canvas"),
      scale = Math.min(1, 340 / Math.max(width, height));
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    const jpg = canvas.toDataURL("image/jpeg", 0.83).split(",")[1];
    return { duration, width, height, jpg, name: file.name };
  } finally {
    video.removeAttribute("src");
    video.load();
    URL.revokeObjectURL(url);
  }
}
function putVideo(data, file, index, total) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    currentImport = xhr;
    const head = new TextEncoder().encode(JSON.stringify(data)),
      size = new ArrayBuffer(4);
    new DataView(size).setUint32(0, head.byteLength);
    xhr.open("POST", "/api/import");
    xhr.setRequestHeader("X-ClipDeck", session);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.responseType = "json";
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        localStep =
          index +
          " / " +
          total +
          " · " +
          file.name +
          " · " +
          Math.min(100, Math.round((e.loaded / e.total) * 100)) +
          "%";
        runBanner();
      }
    };
    xhr.onload = () => {
      currentImport = null;
      const msg = xhr.response;
      if (xhr.status !== 200 || !msg?.state) {
        reject(Error(msg?.error || "本机未保存成功。请刷新核对。"));
        return;
      }
      receive(msg.state);
      resolve(msg.id);
    };
    xhr.onerror = () => {
      currentImport = null;
      reject(Error("本机服务没有响应。请检查启动窗口。"));
    };
    xhr.onabort = () => {
      currentImport = null;
      reject(Error("已取消。"));
    };
    xhr.send(
      new Blob([size, head, file], { type: "application/octet-stream" }),
    );
  });
}
async function importVideos(input, replace = "") {
  if (busy() || !input.length) return;
  if (demo) {
    toast("示例演练中。退出后再导入自己的视频。", true);
    return;
  }
  if (offline) {
    envModal();
    return;
  }
  if (dlg.open) {
    toast("请先关闭当前窗口。", true);
    return;
  }
  const files = Array.from(input);
  await flushCaptions();
  if (busy() || demo || offline || dlg.open) return;
  undo = null;
  importing = true;
  importStop = false;
  hideResult = true;
  localStep = "正在读取视频…";
  navigate("queue");
  const added = [],
    problems = [];
  try {
    for (const [index, file] of files.entries()) {
      if (importStop) break;
      localStep = index + 1 + " / " + files.length + " · " + file.name;
      runBanner();
      try {
        const meta = await readVideo(file);
        if (importStop) break;
        const id = await putVideo(
          { ...meta, relink: replace || undefined },
          file,
          index + 1,
          files.length,
        );
        added.push(id);
      } catch (e) {
        if (!importStop) problems.push([file.name, e.message]);
      }
    }
  } finally {
    importing = false;
    localStep = "";
    currentImport = null;
    relink = null;
    if (added.length) selected = new Set(added);
    await poll(true);
    render();
  }
  if (problems.length) {
    modal(
      "已加入 " + added.length + " 条，跳过 " + problems.length + " 条",
      problems
        .map(
          ([n, e]) =>
            '<div class="detail-row"><b>' +
            esc(n) +
            "</b><span>" +
            esc(e) +
            "</span></div>",
        )
        .join(""),
      doneBtn(),
    );
  } else if (importStop)
    toast("已停止导入，保留已添加的 " + added.length + " 条。");
  else
    toast(
      replace
        ? "已重新定位视频，保留原来的设置。"
        : "已导入 " + added.length + " 条视频，已勾选本次新加入的任务。",
    );
  if (added.length) reveal(added[0]);
}
function confirmRemove(list) {
  const ids = list.map((j) => j.id);
  modal(
    "移除 " + ids.length + " 条任务？",
    "<p>将移除所选任务。其他任务仍使用的副本和原视频文件都会保留。</p>",
    btn("close", "取消") + btn("confirm", "移除任务", "", "danger"),
    async () => {
      undo = null;
      await send("remove", { ids });
    },
  );
}
function clearLogin(id) {
  modal(
    "移除 @" + account(id).handle + "？",
    "<p>这台电脑上的专用 Chrome 登录资料将被删除，尚未提交的任务要重新选择账号。TikTok 账号和已发布作品不会被删除。</p>",
    btn("close", "取消") + btn("confirm", "移除登录资料", "", "danger"),
    () => send("forget", { id }),
  );
}
function resolveJob(j) {
  modal(
    "核对 @" + j.handle + " 的结果",
    "<p>请先到 Studio 查看「" +
      esc(j.name) +
      "」是否已提交，包括正在审核的作品。拿不准时请保持待核对，不要重发。</p>",
    btn("close", "稍后核对") +
      btn("unposted", "确认未提交，退回队列", "", "", false, j.id) +
      btn("confirm", "已确认提交", "check", "primary"),
    () => send("resolve", { ids: [j.id], posted: true }),
  );
}
async function saveCaption(id) {
  clearTimeout(timers.get(id));
  timers.delete(id);
  const j = lookup(id);
  if (!editing.has(id) || !editable(j)) return;
  const val = editing.get(id);
  if (j.caption !== val) {
    undo = null;
    if ($("#doneTime")) $("#doneTime").textContent = "保存中…";
    await send("edit", { ids: [id], changes: { caption: val } });
  }
  if (editing.get(id) === val) {
    editing.delete(id);
    if ($("#doneTime"))
      $("#doneTime").textContent = demo ? "仅在演练中保存" : "已保存";
  }
}
async function flushCaptions() {
  if (composing) throw Error("请先完成文字输入。");
  for (const id of Array.from(editing.keys())) await saveCaption(id);
  await mutation;
}
function captionChanged(el) {
  const { id } = el.dataset;
  editing.set(id, el.value);
  el.nextElementSibling.textContent = el.value.length + " / 2200";
  clearTimeout(timers.get(id));
  if (!composing)
    timers.set(
      id,
      setTimeout(() => saveCaption(id).catch(fail), 400),
    );
}
document.addEventListener("compositionstart", (e) => {
  if (e.target.dataset.field === "caption") composing = true;
});
document.addEventListener("compositionend", (e) => {
  if (e.target.dataset.field === "caption") {
    composing = false;
    captionChanged(e.target);
    if (renderLater) {
      renderLater = false;
      render();
    }
  }
});
document.addEventListener("input", (e) => {
  if (e.target.dataset.field === "caption") captionChanged(e.target);
  if (e.target.id === "search") {
    search = e.target.value;
    $("#records").innerHTML = historyRows();
  }
});
document.addEventListener("change", (e) => {
  const el = e.target,
    { id, field } = el.dataset,
    val = el.value;
  if (el.id === "files") {
    const files = Array.from(el.files);
    if (files.length) void importVideos(files, relink).catch(fail);
    return;
  }
  if (field === "all") {
    selected = new Set(
      el.checked
        ? queue()
            .filter(editable)
            .map((j) => j.id)
        : [],
    );
    refresh();
    return;
  }
  if (field === "checked") {
    if (el.checked) selected.add(id);
    else selected.delete(id);
    refresh();
    return;
  }
  if (
    field === "caption" ||
    !["bulkAccount", "bulkVisibility", "account", "visibility"].includes(field)
  )
    return;
  const isBulk = field.startsWith("bulk");
  if (isBulk && !val) return;
  const list = isBulk ? picked() : [lookup(id)];
  const key = ["bulkAccount", "account"].includes(field)
    ? "account"
    : "visibility";
  void (async () => {
    await flushCaptions();
    await setRows(
      list,
      list.map(() => ({ [key]: val })),
      isBulk,
    );
  })().catch((e) => {
    render();
    fail(e);
  });
});
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-act]");
  if (!el || el.disabled) return;
  const { act, id } = el.dataset;
  if (act === "pick") {
    pick();
    return;
  }
  if (act === "relink") {
    pick(id);
    return;
  }
  if (act === "close") {
    dlg.close();
    return;
  }
  if (act === "copy") {
    if (lookup(id)?.url)
      navigator.clipboard
        .writeText(lookup(id).url)
        .then(() => toast("已复制作品链接。"))
        .catch(() => toast("复制失败，请打开作品后复制网址。", true));
    return;
  }
  if (act === "stop") {
    if (importing) {
      importStop = true;
      currentImport?.abort();
    } else void send("stop").catch(fail);
    return;
  }
  if (act === "confirm") {
    if (!confirmFn || dialogPending) return;
    dialogPending = true;
    el.disabled = true;
    const action = confirmFn,
      options = all("[data-field=roundMember]:checked", dlg).map(
        (el) => el.value,
      ),
      autoConfirm = $("#autoConfirm")?.checked === true,
      txt = $("#appendText")?.value.trim();
    confirmFn = null;
    dlg.close();
    Promise.resolve()
      .then(() => action(txt, options, autoConfirm))
      .catch(fail)
      .finally(() => {
        dialogPending = false;
      });
    return;
  }
  if (act === "unposted") {
    dlg.close();
    void send("resolve", { ids: [id], posted: false })
      .then(() => {
        hideResult = true;
        navigate("queue");
        reveal(id);
      })
      .catch(fail);
    return;
  }
  void (async () => {
    await flushCaptions();
    if (tabs.some(([key]) => act === key)) {
      navigate(act);
      return;
    }
    const list = picked();
    switch (act) {
      case "reload":
        location.reload();
        break;
      case "environment":
        envModal();
        break;
      case "help":
        help();
        break;
      case "demo":
      case "resetDemo":
        if (dlg.open) dlg.close();
        startDemo();
        break;
      case "exitDemo":
        exitDemo();
        break;
      case "login":
      case "studio":
        if (demo) return;
        if (!addAccount()) {
          envModal();
          return;
        }
        await send(act, { id });
        window.scrollTo({ top: 0 });
        break;
      case "focus":
      case "receipt":
        if (demo) return;
        await send(act, { id });
        if (act === "receipt") window.scrollTo({ top: 0 });
        break;
      case "checkAccounts":
        await send("check", { ids: s.accounts.map((a) => a.id) });
        break;
      case "selectAccount":
      case "selectOne":
      case "selectFailed": {
        const rows = queue().filter(
          (j) =>
            editable(j) &&
            (act === "selectOne"
              ? j.id === id
              : act === "selectAccount"
                ? j.account === id
                : j.status === "failed" && s.batch.includes(j.id)),
        );
        selected = new Set(rows.map((j) => j.id));
        navigate("queue");
        if (rows[0]) reveal(rows[0].id);
        break;
      }
      case "filter":
        filter = id;
        render();
        break;
      case "showUnknown":
        filter = "uncertain";
        search = "";
        tab = "history";
        render();
        window.scrollTo({ top: 0 });
        break;
      case "clearFilters":
        filter = "all";
        search = "";
        render();
        break;
      case "dismiss":
        hideResult = true;
        render();
        break;
      case "preview":
        openPreview(lookup(id));
        break;
      case "captionInfo": {
        const j = lookup(id);
        modal(
          "发布文案",
          '<p class="fine">' +
            esc(j.name) +
            "　@" +
            esc(j.handle) +
            '</p><p class="caption">' +
            esc(j.caption) +
            "</p>",
          doneBtn(),
        );
        break;
      }
      case "locate":
        locate(list);
        break;
      case "distribute":
        showDistribute(id ? [lookup(id)] : list);
        break;
      case "timing":
        showTiming(id ? [lookup(id)] : list);
        break;
      case "cancelPlan":
        cancelPlan(id);
        break;
      case "round":
        showRound(list);
        break;
      case "suffix":
        suffix(list);
        break;
      case "undo": {
        if (undo && s.revision === undo.rev) {
          const { ids, before } = undo;
          await setRows(ids.map(lookup), before, false);
          toast("已撤销上次批量设置。");
        }
        break;
      }
      case "review":
        await review(list);
        break;
      case "remove":
      case "removeBatch":
        confirmRemove(id ? [lookup(id)] : list);
        break;
      case "forget":
        clearLogin(id);
        break;
      case "resolve":
        resolveJob(lookup(id));
        break;
    }
  })().catch(fail);
});
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "o" && !dlg.open) {
    e.preventDefault();
    pick();
  }
});
let depth = 0;
window.addEventListener("dragenter", (e) => {
  if (!e.dataTransfer?.types.includes("Files")) return;
  e.preventDefault();
  depth++;
  if (!busy() && !dlg.open && !demo) $("#drop").hidden = false;
});
window.addEventListener("dragover", (e) => {
  if (e.dataTransfer?.types.includes("Files")) e.preventDefault();
});
window.addEventListener("dragleave", () => {
  if (--depth <= 0) {
    depth = 0;
    $("#drop").hidden = true;
  }
});
window.addEventListener("drop", (e) => {
  e.preventDefault();
  depth = 0;
  $("#drop").hidden = true;
  void importVideos(Array.from(e.dataTransfer.files)).catch(fail);
});
document.addEventListener(
  "error",
  (e) => {
    if (e.target?.matches?.(".thumb img")) e.target.hidden = true;
  },
  true,
);
window.addEventListener("beforeunload", (e) => {
  if (editing.size || importing || (!demo && s.busy === "publish")) {
    e.preventDefault();
    e.returnValue = "";
  }
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !demo && !importing) void poll(true);
});
setInterval(() => {
  for (const target of all("[data-remaining]"))
    target.textContent = secondsUntil(Number(target.dataset.remaining));
  const remaining = $("#promptTime");
  if (remaining && s.prompt?.until)
    remaining.textContent = timeLeft(s.prompt.until);
  const el = $("#elapsed");
  if (el && s.busy && s.stageTime && !demo) {
    const t = Math.max(0, Math.floor(Date.now() / 1000 - s.stageTime));
    el.textContent =
      t >= 5
        ? "· 已等待 " +
          (t >= 60 ? Math.floor(t / 60) + " 分 " : "") +
          (t % 60) +
          " 秒"
        : "";
  }
}, 1000);
$("#help").innerHTML = ico("question");
if (!session) render();
else void loop();
