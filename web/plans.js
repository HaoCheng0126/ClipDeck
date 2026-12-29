"use strict";

// One source can have many destinations. Each destination keeps its own review,
// timing and submission boundary. No browser timer can enqueue or submit a post.
function choicesFor(a) {
  return Object.fromEntries(
    Object.entries(privacy).filter(
      ([id]) => !a?.audiences?.length || a.audiences.includes(id),
    ),
  );
}
function sharedChoices(list) {
  return Object.fromEntries(
    Object.entries(privacy).filter(([id]) =>
      list.every((j) => Object.hasOwn(choicesFor(account(j.account)), id)),
    ),
  );
}
function audienceNote(a) {
  if (!a?.audiences?.length) return "可见范围将在发布前核对";
  const values = Object.values(choicesFor(a)).join("、");
  return (
    (a.audienceSource === "studio" ? "Studio 可选 " : "账号可选 ") + values
  );
}
function sourceOf(j) {
  return j.sourceId || j.id;
}
function sourceCount(list) {
  return new Set(list.map(sourceOf)).size;
}
function duplicateDestination(j) {
  return (
    j.account &&
    editable(j) &&
    queue().some(
      (k) =>
        k.id !== j.id &&
        editable(k) &&
        sourceOf(k) === sourceOf(j) &&
        k.account === j.account,
    )
  );
}
function expired(j) {
  return !!j.publishAt && j.publishAt * 1000 <= Date.now() && editable(j);
}
function ordered(list) {
  return [...list].sort((x, y) => (x.publishAt || 0) - (y.publishAt || 0));
}
function planTimes(list) {
  let stamp = Math.ceil(Date.now() / 1000);
  return ordered(list).map((job, i) => {
    const gap = i ? job.interval || 0 : 0;
    stamp = Math.max(stamp + gap, job.publishAt || 0);
    return { job, stamp, gap };
  });
}
function two(n) {
  return String(n).padStart(2, "0");
}
function inputDate(ts) {
  const d = new Date(ts * 1000);
  return (
    d.getFullYear() +
    "-" +
    two(d.getMonth() + 1) +
    "-" +
    two(d.getDate()) +
    "T" +
    two(d.getHours()) +
    ":" +
    two(d.getMinutes()) +
    ":" +
    two(d.getSeconds())
  );
}
function localTime(ts, full = false) {
  const v = inputDate(Math.ceil(ts)),
    today = inputDate(Date.now() / 1000);
  const day =
    v.slice(0, 10) === today.slice(0, 10)
      ? "今天"
      : v.slice(0, 4) === today.slice(0, 4)
        ? v.slice(5, 10).replace("-", "/")
        : v.slice(0, 10);
  return (
    (full ? v.slice(0, 10) : day) +
    " " +
    v.slice(11, full || v.slice(-2) !== "00" ? 19 : 16)
  );
}
function gapLabel(sec) {
  if (!sec) return "连续发布";
  if (sec % 3600 === 0) return sec / 3600 + " 小时";
  return sec % 60 === 0 ? sec / 60 + " 分钟" : sec + " 秒";
}
function secondsUntil(ts) {
  const seconds = Math.max(0, Math.ceil(ts - Date.now() / 1000));
  if (!seconds) return s.busy ? "等待上一项完成" : "即将开始";
  if (seconds >= 86400)
    return (
      Math.floor(seconds / 86400) +
      " 天 " +
      Math.floor((seconds % 86400) / 3600) +
      " 小时后"
    );
  if (seconds >= 3600)
    return (
      Math.floor(seconds / 3600) +
      " 小时 " +
      Math.floor((seconds % 3600) / 60) +
      " 分钟后"
    );
  return Math.floor(seconds / 60) + " 分 " + two(seconds % 60) + " 秒后";
}
function previewMap() {
  let offset = 0;
  return new Map(
    planTimes(picked()).map(({ job, stamp, gap }, index) => {
      offset += gap;
      return [job.id, { index, stamp, gap, offset }];
    }),
  );
}
function timeCell(j, disabled, estimate) {
  const ts =
    j.dueAt || (j.publishAt && estimate ? estimate.stamp : j.publishAt);
  const primary = expired(j)
    ? "时间已过"
    : ts
      ? localTime(ts)
      : estimate?.offset
        ? "至少 " + gapLabel(estimate.offset) + " 后"
        : "立即发布";
  const detail =
    estimate?.gap || (j.interval && !estimate && j.position !== 1)
      ? "间隔 " + gapLabel(j.interval)
      : "";
  return (
    '<div class="timecell"><button class="reset ' +
    (ts || detail ? "timed " : "") +
    (expired(j) ? "past" : "") +
    '" data-act="timing" data-id="' +
    esc(j.id) +
    '" title="' +
    esc(
      (ts ? localTime(ts, true) : "立即发布") +
        " · " +
        (detail || "设置时间和间隔"),
    ) +
    '" ' +
    (disabled ? "disabled" : "") +
    "><span>" +
    esc(primary) +
    "</span>" +
    (detail ? "<small>" + esc(detail) + "</small>" : "") +
    "</button></div>"
  );
}
function planSummary() {
  const plans = new Map();
  for (const j of queue()
    .filter((j) => j.status === "scheduled")
    .sort((a, b) => a.dueAt - b.dueAt || a.position - b.position)) {
    if (!plans.has(j.planId)) plans.set(j.planId, []);
    plans.get(j.planId).push(j);
  }
  return [...plans]
    .map(([id, jobs]) => {
      const head = jobs[0],
        active = s.busy === "publish" && lookup(s.active)?.planId === id;
      const text = active
        ? "上一条核对完成后" +
          (head.interval ? "再等 " + gapLabel(head.interval) : "继续")
        : "最早 " +
          localTime(head.dueAt, true) +
          ' · <span data-remaining="' +
          head.dueAt +
          '">' +
          secondsUntil(head.dueAt) +
          "</span>";
      return (
        '<section class="planned">' +
        ico("clock") +
        "<div><b>等待发布 " +
        jobs.length +
        " 条</b><span>" +
        text +
        "</span><small>下一条为 " +
        esc(head.name) +
        " · @" +
        esc(nameOf(head)) +
        " · " +
        privacy[head.visibility] +
        "。请保持电脑唤醒、启动窗口运行。</small></div>" +
        btn("cancelPlan", "取消计划", "", "", busy(), id) +
        "</section>"
      );
    })
    .join("");
}
function cancelPlan(id) {
  const jobs = queue().filter(
    (j) => j.status === "scheduled" && j.planId === id,
  );
  if (!jobs.length) return;
  const rev = s.revision;
  modal(
    "取消这批定时发布？",
    "<p>以下 " +
      jobs.length +
      " 条尚未开始的任务会退回待发布队列，保留视频、账号、文案和可见范围。已提交的作品不受影响。</p>" +
      jobs
        .map(
          (j) =>
            '<div class="pair"><span class="cut">' +
            esc(j.name) +
            "</span><b>@" +
            esc(nameOf(j)) +
            "</b></div>",
        )
        .join(""),
    btn("close", "保留计划") + btn("confirm", "取消并退回队列", "", "primary"),
    async () => {
      if (rev !== s.revision || busy())
        throw Error("计划状态已变化，请再核对一次。");
      hideResult = true;
      await send("cancelPlan", { planId: id });
    },
  );
}
function showDistribute(list) {
  if (!list.length) return;
  if (sourceCount(list) !== list.length) {
    toast("同一视频只需勾选一行。已有任务的账号会自动标出。", true);
    return;
  }
  const rev = s.revision;
  const conflicts = (a) =>
    list.some(
      (j) =>
        j.blocked?.[a.id] ||
        queue().some(
          (o) =>
            o.id !== j.id && sourceOf(o) === sourceOf(j) && o.account === a.id,
        ),
    );
  const rows = s.accounts
    .map((a) => {
      const occupied = conflicts(a);
      const assigned = list.every((j) => j.account === a.id);
      const same = list.every((j) => j.visibility === list[0].visibility);
      const choices = choicesFor(a);
      const keep =
        same &&
        (assigned || list[0].visibility === "only_you") &&
        choices[list[0].visibility];
      return (
        '<div class="dest' +
        (occupied ? " occupied" : "") +
        '"><label><input type="checkbox" data-field="targetAccount" value="' +
        esc(a.id) +
        '" ' +
        (occupied ? "disabled" : assigned ? "checked" : "") +
        ">" +
        avatar(a) +
        "<span><b>@" +
        esc(a.handle) +
        "</b><small>" +
        esc(occupied ? "已有相同视频的任务或记录" : audienceNote(a)) +
        "</small></span></label>" +
        (occupied
          ? "<small>已占用</small>"
          : select(
              "targetScope",
              a.id,
              choices,
              keep ? list[0].visibility : "",
              "稍后选择",
              !assigned,
            )) +
        "</div>"
      );
    })
    .join("");
  let targets = [];
  modal(
    "分发到多个账号",
    "<p>为" +
      (list.length === 1
        ? "「" + esc(list[0].name) + "」"
        : "所选 " + list.length + " 条视频") +
      "勾选发布账号。每个账号单独一行，文案和时间之后都能改。</p>" +
      '<div class="dest-list">' +
      rows +
      "</div>" +
      (s.accounts.length < 2
        ? '<p class="fine">要发到更多账号，请先在「账号管理」里添加另一个账号。</p>'
        : "") +
      '<div id="destSummary" aria-live="polite"></div>',
    btn("close", "取消") + btn("confirm", "应用分配", "check", "primary", true),
    async () => {
      if (rev !== s.revision || busy()) throw Error("任务已变化，请重新分配。");
      if (!targets.length) return;
      const ids = list.map((j) => j.id);
      undo = null;
      const previous = new Set(s.jobs.map((j) => j.id));
      await send("distribute", { ids, targets });
      ids.forEach((id) => selected.add(id));
      s.jobs
        .filter((j) => !previous.has(j.id))
        .forEach((j) => selected.add(j.id));
      refresh();
      if (demo)
        toast("已分配 " + ids.length * targets.length + " 条示例任务。");
    },
    "distribute",
  );
  const preview = () => {
    targets = [];
    for (const box of all("[data-field=targetAccount]", dlg)) {
      const field = box.closest(".dest").querySelector("select");
      if (!field) continue;
      field.disabled = !box.checked;
      if (box.checked)
        targets.push({ account: box.value, visibility: field.value });
    }
    const n = targets.length * list.length;
    const unfilled = targets.filter((t) => !t.visibility).length * list.length;
    $("#destSummary").textContent = n
      ? list.length +
        " 条视频 × " +
        targets.length +
        " 个账号，共 " +
        n +
        " 次发布" +
        (unfilled ? "，其中 " + unfilled + " 条待选可见范围。" : "。")
      : "请至少选择一个账号。";
    const b = dlg.querySelector("[data-act=confirm]");
    b.disabled = !n;
    b.textContent = n ? "生成 " + n + " 条任务" : "应用分配";
  };
  dlg.querySelector(".dest-list").addEventListener("change", preview);
  preview();
}
function showTiming(list) {
  if (!list.length || list.some((j) => !editable(j))) return;
  const rev = s.revision,
    base = list[0],
    multiple = list.length > 1;
  const mixedTime = list.some(
    (j) => (j.publishAt || 0) !== (base.publishAt || 0),
  );
  const mixedGap = list.some((j) => (j.interval || 0) !== (base.interval || 0));
  const scheduled = !!base.publishAt && !mixedTime;
  const gap = base.interval || 0;
  const start =
    scheduled && !expired(base)
      ? base.publishAt
      : Math.ceil((Date.now() / 1000 + 600) / 60) * 60;
  const unit = gap && !(gap % 3600) ? 3600 : gap % 60 ? 1 : 60;
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  let rows = [];
  modal(
    multiple ? "设置发布时间与间隔" : "设置发布时间",
    '<section class="timing-form"><div class="time-modes">' +
      (mixedTime
        ? '<label><input type="radio" name="when" value="keep" checked>保留各自时间</label>'
        : "") +
      '<label><input type="radio" name="when" value="now" ' +
      (!scheduled && !mixedTime ? "checked" : "") +
      ">立即开始</label>" +
      '<label><input type="radio" name="when" value="later" ' +
      (scheduled ? "checked" : "") +
      ">定时开始</label></div>" +
      '<div class="start-at"><input type="datetime-local" id="publishAt" step="1" aria-label="定时开始时间" value="' +
      inputDate(start) +
      '"><small>本机时间 · ' +
      esc(zone) +
      "</small></div>" +
      '<div class="gap-options"><label for="gap">发布间隔</label><div><input id="gap" type="number" inputmode="numeric" min="0" step="1" value="' +
      (mixedGap ? "" : gap / unit) +
      '" placeholder="保留" aria-label="发布间隔">' +
      '<select id="gapUnit" aria-label="间隔单位">' +
      [
        [60, "分钟"],
        [3600, "小时"],
        [1, "秒"],
      ]
        .map(
          ([v, k]) =>
            '<option value="' +
            v +
            '" ' +
            (unit === v ? "selected" : "") +
            ">" +
            k +
            "</option>",
        )
        .join("") +
      "</select></div>" +
      '<div class="gap-picks">' +
      [0, 1, 5, 15, 30]
        .map(
          (n) =>
            '<button type="button" data-gap="' +
            n +
            '">' +
            (n ? n + " 分钟" : "不间隔") +
            "</button>",
        )
        .join("") +
      "</div></div>" +
      '<p class="fine">间隔从上一条完成核对后算起。第一条直接按开始时间执行，设置为 0 会连续发布。</p>' +
      '<div id="whenPreview" aria-live="polite"></div>' +
      '<p class="fine">' +
      (demo
        ? "演练会快进时间，不上传视频。"
        : "确认批次后才会生效。请保持电脑唤醒并运行启动窗口。超过计划时间 2 分钟仍未启动的任务会退回队列。") +
      "</p></section>",
    btn("close", "取消") +
      btn("confirm", "应用到 " + list.length + " 条", "check", "primary"),
    async () => {
      if (rev !== s.revision || busy())
        throw Error("任务已变化，请重新设置时间。");
      if (!rows.length) return;
      await setRows(list, rows);
      toast("已保存时间，核对并确认批次后生效。");
    },
    "timing",
  );
  const form = dlg.querySelector(".timing-form");
  const preview = () => {
    const mode = form.querySelector("[name=when]:checked").value;
    const later = mode === "later",
      at = $("#publishAt"),
      value = $("#gap").value;
    at.disabled = !later;
    const date = later ? Date.parse(at.value) / 1000 : 0;
    const gap = valueAsNumber(value) * Number($("#gapUnit").value);
    const retain = mixedGap && !value;
    const invalid =
      later &&
      (!Number.isInteger(date) ||
        date <= Date.now() / 1000 ||
        inputDate(date).slice(0, 16) !== at.value.slice(0, 16))
        ? "请选择本机未来的有效时间。"
        : !retain &&
            (!Number.isInteger(gap) ||
              gap < 0 ||
              gap > 604800 ||
              !$("#gap").validity.valid)
          ? "请输入 0 秒到 7 天之间的整数间隔。"
          : "";
    const confirm = dlg.querySelector("[data-act=confirm]");
    confirm.disabled = !!invalid;
    for (const b of all("button[data-gap]", form)) {
      b.setAttribute(
        "aria-pressed",
        String(!retain && Number(b.dataset.gap) * 60 === gap),
      );
    }
    if (invalid) {
      rows = [];
      $("#whenPreview").innerHTML =
        '<span class="warnText">' + invalid + "</span>";
      return;
    }
    rows = list.map((j) => ({
      ...(mode === "keep" ? {} : { publishAt: date }),
      ...(retain ? {} : { interval: gap }),
    }));
    const times = planTimes(list.map((j, i) => ({ ...j, ...rows[i] })));
    $("#whenPreview").innerHTML =
      "<strong>预计最早开始时间</strong>" +
      '<div class="time-preview">' +
      times
        .map(
          ({ job, stamp }, i) =>
            '<div><span class="cut">' +
            esc(job.name) +
            '</span><span class="cut">' +
            esc(job.account ? "@" + nameOf(job) : "待分配") +
            "</span><b>" +
            (!i && !job.publishAt ? "确认后立即" : localTime(stamp)) +
            "</b></div>",
        )
        .join("") +
      "</div><small>按时间从早到晚执行。上传、检查或弹窗可能让后续任务顺延。</small>";
  };
  function valueAsNumber(value) {
    return value === "" ? NaN : Number(value);
  }
  form.addEventListener("change", preview);
  form.addEventListener("input", preview);
  for (const b of all("button[data-gap]", form))
    b.addEventListener("click", () => {
      $("#gap").value = b.dataset.gap;
      $("#gapUnit").value = "60";
      preview();
    });
  preview();
}
