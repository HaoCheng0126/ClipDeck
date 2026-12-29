"use strict";
// Separate in-memory model. No calls to the helper, Chrome, storage or TikTok.
function exampleWorkspace() {
  const sources = [
    ["sea", "海边的风.mp4", "给自己放一天假，去海边吹吹风。 #海边", 7, 487000],
    ["fields", "山谷热气球.mp4", "在山谷里，追一趟日出。 #旅行日记", 6, 595000],
    ["train", "落日列车.mp4", "下班路上，和落日坐同一班车。", 8, 447000],
  ];
  const accounts = [
    {
      id: "demo-a",
      handle: "coast.studio",
      audiences: ["everyone", "friends", "only_you"],
    },
    {
      id: "demo-b",
      handle: "slow.day",
      audiences: ["followers", "friends", "only_you"],
    },
  ];
  const jobs = sources.map(([asset, name, caption, duration, size], i) => ({
    id: "demo-" + i,
    sourceId: "demo-" + i,
    asset,
    name,
    caption,
    duration,
    size,
    width: 450,
    height: 800,
    status: "draft",
    note: "",
    account: accounts[i % 2].id,
    handle: "",
    visibility: ["everyone", "friends", "only_you"][i],
    blocked: {},
  }));
  return {
    accounts,
    jobs,
    busy: "",
    message: "",
    active: "",
    batch: [],
    stageTime: 0,
    chrome: true,
    version: 1,
    revision: 0,
  };
}
function demoEdit(model, req) {
  const ids = req.ids || [],
    items = ids.map((id) => model.jobs.find((j) => j.id === id));
  if (req.op === "remove")
    model.jobs = model.jobs.filter((j) => !ids.includes(j.id));
  else if (req.op === "distribute") {
    model.jobs = model.jobs.flatMap((j) =>
      ids.includes(j.id)
        ? req.targets.map((a, i) => ({
            ...j,
            ...a,
            id: i ? j.id + "-copy-" + i + "-" + model.revision : j.id,
          }))
        : [j],
    );
  } else if (["edit", "assign"].includes(req.op)) {
    items.forEach((j, i) =>
      Object.assign(j, req.rows ? req.rows[i] : req.changes),
    );
  } else throw Error("此操作仅可在真实工作台使用。");
  model.revision++;
  return model;
}
async function demoRun(model, ids, display) {
  model.busy = "publish";
  model.batch = [...ids];
  model.stopping = false;
  const items = ids.map((id) => model.jobs.find((j) => j.id === id));
  items.forEach((j) => {
    j.status = "queued";
    j.handle = model.accounts.find((a) => a.id === j.account).handle;
  });
  display();
  for (const j of items) {
    if (model.stopping) break;
    model.active = j.id;
    if (j.publishAt || (items.indexOf(j) > 0 && j.interval)) {
      model.message = "模拟等待计划时间和间隔，演练将快进";
      model.stageTime = Date.now() / 1000;
      display();
      await new Promise((resolve) => setTimeout(resolve, 900));
      if (model.stopping) break;
    }
    for (const [status, msg, mode] of [
      ["working", "模拟核对账号"],
      ["working", "模拟上传视频"],
      ["working", "模拟等待音乐和内容检查", "wait"],
      ["committed", "模拟核对设置并确认常规发布弹窗", "auto"],
      ["committed", "模拟接收回执"],
    ]) {
      j.status = status;
      model.message = msg;
      model.prompt = mode ? { mode } : null;
      model.stageTime = Date.now() / 1000;
      display();
      await new Promise((resolve) => setTimeout(resolve, 520));
      if (model.stopping) break;
    }
    if (!model.stopping) {
      j.status = "submitted";
      j.note = "演练完成，没有上传或发布。";
      j.time = "示例记录";
    }
  }
  items.forEach((j) => {
    if (j.status !== "submitted") j.status = "draft";
  });
  model.active = "";
  model.busy = "";
  model.message = "";
  model.prompt = null;
  model.stopping = false;
  display();
}
