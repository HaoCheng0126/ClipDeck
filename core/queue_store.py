"""The persisted submit boundary separates safe retries from possible duplicates."""

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

import browser
import planner
import receipts
import settings
from playwright.sync_api import TimeoutError as BrowserTimeout
from vendor.studio_form import LABELS, PauseBatch, StudioError

EDITABLE = {"draft", "failed"}
ACTIVE = {"queued", "working", "committed"}
TYPES = {".mp4", ".mov", ".m4v", ".webm"}


def require(ok, message):
    if not ok:
        raise StudioError(message)


def uid():
    return uuid.uuid4().hex


def stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def remember(job):
    """Keep a bounded record of the previous outcome before changing the job."""
    if not job.get("note") or not job.get("time"):
        return
    event = {key: job[key] for key in ("time", "status", "handle", "note")}
    previous = job.get("history", [])
    if not previous or previous[-1] != event:
        job["history"] = [*previous[-7:], event]


def failure_reason(exc, stage):
    if isinstance(exc, StudioError):
        return str(exc)
    if isinstance(exc, BrowserTimeout):
        # Inspect the Playwright diagnostic locally. Its full text could include
        # media paths and account content, so never persist the raw call log.
        if "intercepts pointer events" in str(exc):
            if "react-joyride" in str(exc):
                return f"{stage}时，TikTok 新功能引导遮挡了操作区域。请在 Chrome 中关闭引导后重试。"
            return f"{stage}时，网页弹窗挡住了操作区域。请在 Chrome 中查看提示。"
        return f"{stage}超时。请检查 TikTok 页面是否需要验证，或网络是否中断。"
    if isinstance(exc, OSError):
        return f"{stage}时本地读写失败，请检查原视频和存储空间。"
    return f"{stage}时操作中断（{type(exc).__name__}）。"


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def tool(name):
    return shutil.which(name, path="/opt/homebrew/bin:/usr/local/bin:/usr/bin")


def probe(path):
    data = {"duration": 0, "size": path.stat().st_size, "width": 0, "height": 0}
    if tool("ffprobe"):
        try:
            result = subprocess.run(
                [
                    tool("ffprobe"),
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file,pipe",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "format=duration:stream=width,height",
                    "-of",
                    "json",
                    str(path),
                ],
                timeout=20,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            meta = json.loads(result.stdout)
            stream = meta["streams"][0]
            data.update(
                duration=round(float(meta["format"].get("duration", 0))),
                width=int(stream["width"]),
                height=int(stream["height"]),
            )
        except Exception as e:
            raise StudioError("无法读取视频轨道，请检查文件。") from e
    return data


def make_thumb(path, to):
    if not tool("ffmpeg") or to.exists():
        return
    try:
        subprocess.run(
            [
                tool("ffmpeg"),
                "-v",
                "error",
                "-nostdin",
                "-protocol_whitelist",
                "file,pipe",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                "scale=200:200:force_original_aspect_ratio=decrease",
                "-q:v",
                "5",
                "-y",
                str(to),
            ],
            check=True,
            timeout=18,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.SubprocessError, OSError):
        to.unlink(missing_ok=True)


class Stopped(Exception):
    pass


class Desk:
    def __init__(self, home, emit):
        self.home = Path(home)
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = self.home / "queue.json"
        self.thumbs = self.home / "Previews"
        self.thumbs.mkdir(mode=0o700, exist_ok=True)
        self.emit = emit
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.busy = ""
        self.message = ""
        self.prompt = None
        self.worker = None
        self.focus = threading.Event()
        self.batch_ids = []
        self.segment_completed = False
        self.active_id = ""
        self.sequence = 0
        self.stage_time = time.time()
        self.latest_notice = ""
        self.feedback = 0
        self.revision = 0
        self.media = self.home / "WebMedia"
        self.media.mkdir(mode=0o700, exist_ok=True)
        data = (
            json.loads(self.db.read_text(encoding="utf-8"))
            if self.db.exists()
            else {"accounts": [], "jobs": []}
        )
        self.accounts = data["accounts"]
        self.jobs = data["jobs"]
        planner.recover(self.jobs)
        for j in self.jobs:
            if j["status"] == "submitted" and not j.get("postId"):
                legacy = re.search(r"作品 ID (\d{13,22})。", j["note"])
                if legacy and receipts.canonical(j["handle"], legacy[1]):
                    j["postId"] = legacy[1]
                    if "Studio 显示所有人" in j["note"]:
                        j["postStatus"] = "everyone"
            if j["status"] == "committed":
                remember(j)
                j.update(
                    status="uncertain",
                    note="上次在提交过程中中断，请到 Studio 核对，避免重复发布。",
                )
            elif j["status"] in ACTIVE:
                j.update(status="draft", note="上次中断，未点击发布。")
        self.persist()

    def profile(self, id):
        require(
            len(id) == 32 and all(c in "0123456789abcdef" for c in id), "账号记录无效"
        )
        return self.home / "Profiles" / id

    def persist(self):
        temp = self.db.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as f:
            json.dump(
                {"jobs": self.jobs, "accounts": self.accounts}, f, ensure_ascii=False
            )
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, self.db)
        self.revision += 1

    def snapshot(self):
        with self.lock:
            prior = {
                (j["hash"], j["handle"]): j["status"]
                for j in self.jobs
                if j["status"] in ("submitted", "uncertain", "scheduled", *ACTIVE)
            }
            sources = {}
            jobs = []
            for j in self.jobs:
                row = {
                    k: v
                    for k, v in j.items()
                    if k not in ("path", "hash", "before", "storageKey", "schedule")
                }
                row["sourceId"] = sources.setdefault(j["hash"], j["id"])
                if plan := j.get("schedule"):
                    row.update(
                        planId=plan["id"],
                        dueAt=plan["due"],
                        position=plan["index"] + 1,
                        total=plan["total"],
                    )
                row["canMatch"] = bool(receipts.restore(j.get("before")))
                if j["status"] in EDITABLE:
                    row["blocked"] = {
                        a["id"]: prior[j["hash"], a["handle"]]
                        for a in self.accounts
                        if (j["hash"], a["handle"]) in prior
                    }
                row["url"] = receipts.canonical(j.get("handle"), j.get("postId"))
                row["missing"] = not Path(j["path"]).is_file()
                jobs.append(row)
            return {
                "jobs": jobs,
                "accounts": [dict(a) for a in self.accounts],
                "busy": self.busy,
                "message": self.message,
                "prompt": dict(self.prompt) if self.prompt else None,
                "stopping": self.stop.is_set(),
                "active": self.active_id,
                "batch": list(self.batch_ids),
                "stageTime": self.stage_time,
                "notice": self.latest_notice,
                "feedback": self.feedback,
                "version": self.sequence,
                "revision": self.revision,
                "chrome": bool(settings.chrome_binary()),
                "grace": planner.GRACE,
            }

    def state(self, notice="", save=False):
        with self.lock:
            if save:
                self.persist()
            if notice:
                self.latest_notice = notice
                self.feedback += 1
            self.sequence += 1
            self.emit({"state": self.snapshot(), "notice": notice})

    def step(self, message, prompt=None):
        with self.lock:
            self.message = message
            # A short dialog excerpt is transient. Never place it in job notes,
            # history, diagnostic strings or the on-disk queue.
            self.prompt = prompt
            self.stage_time = time.time()
            self.state()

    def check(self):
        if self.stop.is_set():
            raise Stopped()

    def start(self, mode, function, *args):
        self.stop.clear()
        self.focus.clear()
        self.stage_time = time.time()
        self.prompt = None
        self.busy = mode
        self.message = {
            "publish": "正在准备发布…",
            "login": "正在打开专用 Chrome 窗口…",
            "studio": "正在打开 TikTok Studio…",
            "import": "正在读取本地文件…",
            "receipt": "正在核对 Studio 记录…",
            "check": "正在检查账号登录状态…",
        }[mode]
        self.state(save=True)

        def run():
            text = ""
            try:
                text = function(*args) or ""
            except Stopped:
                text = "已停止"
            except StudioError as e:
                text = str(e)
                if mode == "login" and args and args[0]:
                    with self.lock:
                        args[0]["issue"] = text
            except Exception as e:  # noqa: BLE001 - always return worker errors to the native UI
                text = (
                    "操作没有完成，请检查窗口与网络后重试（" + type(e).__name__ + "）。"
                )
            finally:
                with self.lock:
                    for j in self.jobs:
                        if j["status"] == "committed":
                            remember(j)
                            j.update(
                                status="uncertain",
                                note="未收到回执，请先到 Studio 核对。",
                            )
                        elif j["status"] in ACTIVE:
                            j.update(status="draft", note="批次已停止，未提交。")
                    if mode == "publish" and args[0][0].get("schedule"):
                        ok = self.segment_completed and not self.stop.is_set()
                        remaining = planner.finish(self.jobs, args[0], ok)
                        if remaining:
                            text = (
                                f"本次已提交 {len(args[0])} 条，余下 {remaining} 条按计划等待。"
                                if ok
                                else text + f" 余下 {remaining} 条已退回队列。"
                            )
                    self.busy = self.message = self.active_id = ""
                    self.prompt = None
                    self.stop.clear()
                    self.state(notice=text, save=True)

        self.worker = threading.Thread(target=run, daemon=False)
        self.worker.start()

    def get(self, ids):
        require(
            isinstance(ids, list) and ids and len(set(ids)) == len(ids),
            "请选择需要操作的视频。",
        )
        jobs = {j["id"]: j for j in self.jobs}
        require(all(i in jobs for i in ids), "列表已变化，请重新选择。")
        return [jobs[i] for i in ids]

    def account(self, id):
        a = next((a for a in self.accounts if a["id"] == id), None)
        require(a, "请先添加并选择 TikTok 账号。")
        return a

    def dispatch(self, req):
        with self.lock:
            op = req["op"]
            if op == "state":
                return self.state()
            if op == "focus":
                self.focus.set()
                return
            if op == "stop":
                if self.busy:
                    self.stop.set()
                    self.step(
                        "正在停止。已提交的任务会保留记录。"
                        if self.busy == "publish"
                        else "正在关闭专用窗口…"
                    )
                return
            if op in ("thumb", "preview"):
                j = self.get([req["id"]])[0]
                if op == "preview":
                    require(Path(j["path"]).is_file(), "找不到源文件，请重新导入。")
                    self.emit({"preview": j["path"]})
                else:
                    f = self.thumbs / (j["hash"] + ".jpg")
                    if f.is_file():
                        self.emit(
                            {
                                "thumb": j["id"],
                                "jpeg": base64.b64encode(f.read_bytes()).decode(),
                            }
                        )
                return
            require(not self.busy, "请等当前操作完成。")
            if op == "import":
                return self.start("import", self.import_files, req["paths"])
            if op == "receipt":
                j = self.get([req.get("id")])[0]
                require(
                    j["status"] in ("submitted", "uncertain")
                    and (
                        receipts.canonical(j["handle"], j.get("postId"))
                        or receipts.restore(j.get("before"))
                    ),
                    "这条作品暂时需要手动到 Studio 核对。",
                )
                a = self.account(j["account"])
                require(a["handle"] == j["handle"], "登录账号与原记录不同。")
                return self.start("receipt", self.recheck, j)
            if op == "check":
                values = [self.account(i) for i in req.get("ids", [])]
                require(
                    values and len(values) == len({v["id"] for v in values}),
                    "请先添加账号。",
                )
                return self.start("check", self.check_accounts, values)
            if op in ("login", "studio"):
                existing = self.account(req["id"]) if req.get("id") else None
                require(op != "studio" or existing, "请先添加账号。")
                return self.start(op, self.connect, existing, op == "studio")
            if op == "forget":
                a = self.account(req["id"])
                require(
                    not any(
                        j["account"] == a["id"]
                        and j["status"] in ("uncertain", "scheduled")
                        for j in self.jobs
                    ),
                    "该账号有定时任务或待核对的提交。请先取消计划或核对记录。",
                )
                profile = self.profile(a["id"])
                if profile.exists():
                    shutil.rmtree(profile)
                self.accounts.remove(a)
                for j in self.jobs:
                    if j["account"] == a["id"] and j["status"] in EDITABLE:
                        remember(j)
                        j.update(account="", handle="", status="draft", note="")
                return self.state("已移除此账号的本地登录资料。", True)
            if op == "cancelPlan":
                group = req.get("planId")
                require(isinstance(group, str) and group, "请选择需要取消的计划。")
                pending = planner.waiting(self.jobs, group)
                require(pending, "计划状态已变化，请刷新后核对。")
                planner.release(pending, "已取消计划，未提交。")
                return self.state(
                    f"已取消 {len(pending)} 条计划，视频和文案仍在队列中。", True
                )
            items = self.get(req["ids"])
            if op == "resolve":
                require(
                    len(items) == 1 and items[0]["status"] == "uncertain",
                    "没有待核对的记录。",
                )
                j = items[0]
                require(type(req.get("posted")) is bool, "请选择实际核对结果。")
                remember(j)
                if req["posted"] is True:
                    j.update(
                        status="submitted", note="已由你在 Studio 核实。", time=stamp()
                    )
                elif req["posted"] is False:
                    j.update(
                        status="draft",
                        note="已手动核实未发布，已退回队列。",
                        time=stamp(),
                    )
                if not req["posted"]:
                    j.pop("before", None)
                self.persist()
                if req["posted"]:
                    self.release_copy(j)
                return self.state()
            require(
                all(j["status"] in EDITABLE for j in items),
                "只能更改待发布或失败的任务。",
            )
            if op == "remove":
                for j in items:
                    self.jobs.remove(j)
                    self.release_copy(j)
                    if not any(x["hash"] == j["hash"] for x in self.jobs):
                        (self.thumbs / (j["hash"] + ".jpg")).unlink(missing_ok=True)
                return self.state("已从列表移除，原文件已保留。", True)
            if op == "distribute":
                return self.distribute(items, req.get("targets"))
            if op in ("assign", "edit"):
                if op == "assign":
                    rows = req.get("rows")
                    require(
                        isinstance(rows, list) and len(rows) == len(items),
                        "分配数量不匹配。",
                    )
                else:
                    changes = req.get("changes")
                    require(isinstance(changes, dict), "不支持的字段。")
                    rows = [dict(changes) for _ in items]
                    for n, row in enumerate(rows):
                        if row.pop("roundRobin", False):
                            require(self.accounts, "请先添加账号。")
                            row["account"] = self.accounts[n % len(self.accounts)]["id"]
                edits = [
                    self.valid_edit(j, row) for j, row in zip(items, rows, strict=True)
                ]
                for j, row in zip(items, edits, strict=True):
                    self.apply_edit(j, row)
                return self.state(save=True)
            if op == "publish":
                auto_confirm = req.get("autoConfirm", True)
                require(type(auto_confirm) is bool, "请确认本批次的弹窗处理方式。")
                # Compare the entire human-reviewed manifest. Never infer a destination.
                require(
                    req.get("review") == [self.manifest(j) for j in items],
                    "任务发生变化，请重新核对。",
                )
                clock = planner.now()
                require(
                    items == sorted(items, key=lambda j: j.get("publishAt", 0)),
                    "请按计划时间从早到晚核对发布顺序。",
                )
                seen = {
                    (j["hash"], j["handle"])
                    for j in self.jobs
                    if j["status"] in ("submitted", "uncertain", "scheduled")
                }
                for j in items:
                    a = self.account(j["account"])
                    planner.validate(j)
                    why = planner.problem(j, a, clock)
                    require(not why, why)
                    require(
                        Path(j["path"]).is_file(), j["name"] + " 已移动，请重新导入。"
                    )
                    key = (j["hash"], a["handle"])
                    require(
                        key not in seen,
                        f"@{a['handle']} 已有相同视频的提交或待核对记录，未启动。",
                    )
                    seen.add(key)
                reviews = [self.manifest(j) for j in items]
                for j in items:
                    remember(j)
                    for field in (
                        "before",
                        "promptActions",
                        "startedAt",
                        "committedAt",
                        "finishedAt",
                    ):
                        j.pop(field, None)
                self.batch_ids = [j["id"] for j in items]
                group = planner.reserve(items, reviews, auto_confirm, clock)
                try:
                    self.persist()
                except OSError:
                    planner.release(items, "保存计划失败，未启动。")
                    raise
                if not self.tick(group):
                    self.state(
                        f"已安排 {len(items)} 次发布，请保持电脑唤醒并运行本机服务。"
                    )
                return
            raise StudioError("操作无效。")

    def valid_edit(self, job, row):
        require(
            isinstance(row, dict)
            and set(row) <= {"caption", "account", "visibility", *planner.TIMING},
            "分配列无效。",
        )
        row = dict(row)
        if "caption" in row:
            require(
                isinstance(row["caption"], str) and len(row["caption"]) <= 2200,
                "每条文案最多 2200 字。",
            )
        if "visibility" in row:
            require(row["visibility"] in ("", *LABELS), "可见范围无效。")
        account_id = row.get("account", job["account"])
        require(isinstance(account_id, str), "账号选择无效。")
        if account_id:
            account = self.account(account_id)
            if row.get("visibility"):
                require(
                    planner.supports(account, row["visibility"]),
                    f"@{account['handle']} 不支持这个可见范围，请重新选择。",
                )
            elif "account" in row and not planner.supports(
                account, job.get("visibility")
            ):
                row["visibility"] = ""
        planner.validate(row)
        if row.get("publishAt"):
            require(row["publishAt"] > planner.now(), "计划时间已过，请重新选择。")
        return row

    @staticmethod
    def apply_edit(job, row):
        remember(job)
        if "account" in row:
            job.pop("target", None)
        job.update(row)
        job.update(status="draft", note="", handle="")

    def distribute(self, items, targets):
        require(
            isinstance(targets, list)
            and targets
            and len(targets) <= len(self.accounts),
            "请选择要发布到的账号。",
        )
        require(
            len({j["hash"] for j in items}) == len(items),
            "同一视频只需勾选一行，再选择多个账号。",
        )
        chosen = {j["id"] for j in items}
        occupied = {
            (j["hash"], j.get("handle") or self.account(j["account"])["handle"])
            for j in self.jobs
            if j["id"] not in chosen and j.get("account")
        }
        groups = {}
        for job in items:
            edits = []
            for target in targets:
                require(
                    isinstance(target, dict)
                    and set(target) <= {"account", "visibility"}
                    and target.get("account"),
                    "请选择正确的账号和可见范围。",
                )
                row = self.valid_edit(job, target)
                handle = self.account(row["account"])["handle"]
                key = (job["hash"], handle)
                require(
                    key not in occupied,
                    f"@{handle} 已有相同视频的任务或记录，请取消勾选这个账号。",
                )
                occupied.add(key)
                edits.append(row)
            groups[job["id"]] = edits
        # Validate every pair before changing a single row. Clones reference
        # the same managed file and never inherit a previous submit boundary.
        result = []
        for job in self.jobs:
            if job["id"] not in groups:
                result.append(job)
                continue
            source = {
                k: job[k]
                for k in (
                    "path",
                    "name",
                    "hash",
                    "size",
                    "width",
                    "height",
                    "duration",
                    "caption",
                    "visibility",
                    "managed",
                    "storageKey",
                    *planner.TIMING,
                )
                if k in job
            }
            if source.get("managed"):
                source.setdefault("storageKey", job["id"])
            for n, row in enumerate(groups[job["id"]]):
                target = (
                    job
                    if not n
                    else dict(source, id=uid(), note="", time="", account="")
                )
                self.apply_edit(target, row)
                result.append(target)
        self.jobs = result
        return self.state(
            f"已分配 {len(items)} 条视频，共 {len(items) * len(targets)} 次发布。", True
        )

    def verify_reservation(self, j):
        plan = j["schedule"]
        require(
            plan["review"] == self.manifest(j)
            and j["hash"] == plan["digest"]
            and j["handle"] == plan["review"]["handle"]
            and type(plan["autoConfirm"]) is bool,
            "计划内容或账号已变化，请重新核对。",
        )
        require(
            planner.supports(self.account(j["account"]), j["visibility"]),
            "账号可见范围已变化，请重新核对。",
        )
        require(
            not any(
                other is not j
                and other["status"] in ("submitted", "uncertain", "scheduled", *ACTIVE)
                and other["handle"] == j["handle"]
                and other["hash"] == j["hash"]
                for other in self.jobs
            ),
            "已有相同视频的任务或提交，请先核对记录。",
        )

    def tick(self, group=None):
        """Claim a due segment exactly once, under the same lock as user actions."""
        with self.lock:
            if self.busy:
                return False
            now = planner.now()
            pending = planner.waiting(self.jobs, group)
            if not pending or pending[0]["schedule"]["due"] > now:
                return False
            first = pending[0]["schedule"]
            batch = planner.waiting(pending, first["id"])
            segment = planner.segment(batch, now)
            try:
                require(
                    now - first["due"] <= planner.GRACE,
                    "已错过计划时间，未补发。请重新安排。",
                )
                for j in segment:
                    self.verify_reservation(j)
            except (StudioError, ValueError, KeyError, TypeError) as e:
                reason = (
                    str(e)
                    if isinstance(e, StudioError)
                    else "计划数据不完整，已取消自动发布。"
                )
                planner.release(batch, reason)
                self.state(reason, True)
                return True
            self.batch_ids = [
                j["id"]
                for j in self.jobs
                if j.get("batchId") == first["id"]
                or j.get("schedule", {}).get("id") == first["id"]
            ]
            for j in segment:
                j.update(status="queued", batchId=first["id"])
            self.segment_completed = False
            try:
                self.start("publish", self.batch, segment, first["autoConfirm"])
            except (OSError, RuntimeError):
                self.busy = self.message = ""
                planner.release(
                    batch, "本机服务无法启动这批任务，未提交。请检查存储空间。"
                )
                self.state("无法保存发布进度，已暂停。", save=True)
            return True

    def set_audiences(self, account, options, source):
        if not options:
            return
        options = [key for key in LABELS if key in options]
        if not options:
            return
        # A matching profile category cannot widen a restricted Studio list.
        if (
            source == "profile"
            and account.get("audienceSource") == "studio"
            and any(
                key in options and key in account["audiences"]
                for key in ("everyone", "followers")
            )
        ):
            return
        account.update(audiences=options, audienceSource=source)
        for job in self.jobs:
            if (
                job["status"] in EDITABLE
                and job["account"] == account["id"]
                and job.get("visibility")
                and job["visibility"] not in options
            ):
                job.update(visibility="", note="账号可见范围已变化，请重新选择。")
        self.state(save=True)

    def manifest(self, j):
        return {
            **{k: j[k] for k in ("id", "name", "caption", "visibility", "account")},
            "handle": self.account(j["account"])["handle"],
            **{key: j[key] for key in planner.TIMING if j.get(key)},
        }

    def import_files(self, paths):
        added = 0
        skipped = []
        for i, s in enumerate(paths):
            self.check()
            p = Path(s).resolve()
            self.step(f"正在读取 {i + 1} / {len(paths)} · {p.name}")
            try:
                require(
                    p.is_file() and p.suffix.lower() in TYPES and p.stat().st_size > 0,
                    "格式不支持或文件为空",
                )
                info = probe(p)
                sha = digest(p)
                require(
                    not any(
                        j["hash"] == sha and j["status"] in EDITABLE for j in self.jobs
                    ),
                    "队列中已有相同视频",
                )
                make_thumb(p, self.thumbs / (sha + ".jpg"))
                with self.lock:
                    self.jobs.append(
                        dict(
                            info,
                            id=uid(),
                            path=str(p),
                            hash=sha,
                            name=p.name,
                            caption=p.stem[:2200],
                            account="",
                            handle="",
                            visibility="",
                            status="draft",
                            note="",
                            time="",
                        )
                    )
                    self.state(save=True)
                added += 1
            except (OSError, StudioError) as e:
                skipped.append(
                    f"{p.name}（{e if isinstance(e, StudioError) else '无法读取文件'}）"
                )
        return f"已导入 {added} 条视频" + (
            f"，跳过 {len(skipped)} 条 · " + "、".join(skipped[:2]) if skipped else ""
        )

    def connect(self, existing, studio):
        id = existing["id"] if existing else uid()
        profile = self.profile(id)
        save = False
        try:
            current = []

            def notify(message):
                self.step(message)

            notify.audiences = current.extend
            name = browser.login(
                profile,
                existing["handle"] if existing else "",
                self.check,
                notify,
                studio,
            )
            if studio:
                return ""
            self.check()
            with self.lock:
                if existing:
                    require(name == existing["handle"], "登录账号不一致。")
                    existing.update(time=stamp(), issue="")
                else:
                    require(
                        not any(a["handle"] == name for a in self.accounts),
                        "此账号已在工作台中。",
                    )
                    self.accounts.append({"id": id, "handle": name, "time": stamp()})
                    for item in self.jobs:
                        if (
                            item["status"] in EDITABLE
                            and not item["account"]
                            and item.get("target") == name
                        ):
                            item["account"] = id
                            item.pop("target", None)
                    save = True
                self.set_audiences(self.account(id), current, "profile")
            return f"已连接 @{name}"
        finally:
            if not existing and not save:
                shutil.rmtree(profile, ignore_errors=True)

    def release_copy(self, j):
        # Only remove a copy we own. Never remove a file imported by the Mac app.
        if any(
            other is not j
            and other["path"] == j["path"]
            and other["status"] != "submitted"
            for other in self.jobs
        ):
            return
        token = j.get("storageKey", j["id"])
        if not j.get("managed") or not re.fullmatch(r"[a-f0-9]{32}", token):
            return
        folder = self.media / token
        file = Path(j["path"])
        if file.parent == folder and not folder.is_symlink() and file.name == j["name"]:
            try:
                file.unlink(missing_ok=True)
                folder.rmdir()
            except OSError:
                pass

    def capture_link(self, j, result):
        vid = result["postId"]
        require(
            receipts.canonical(j["handle"], vid)
            and not any(
                item.get("postId") == vid and item is not j for item in self.jobs
            ),
            "作品链接有冲突，需要人工核对。",
        )
        j.update(postId=vid, postStatus=result["postStatus"], checked=stamp())
        j.pop("before", None)
        return receipts.describe(j["postStatus"], j.get("visibility"))

    def recheck(self, j):
        if not j.get("postId"):
            result = browser.find_receipt(
                self.profile(j["account"]), j, self.step, self.check
            )
            with self.lock:
                remember(j)
                note = self.capture_link(j, result)
                j.update(status="submitted", note=note)
                self.persist()
                self.release_copy(j)
            return "已在 Studio 核实新作品。" + note
        status = browser.refresh_receipt(
            self.profile(j["account"]), j["handle"], j["postId"], self.step, self.check
        )
        require(status != "submitted", "Studio 暂时未显示可见范围，保留上次结果。")
        with self.lock:
            if j.get("postStatus") != status:
                remember(j)
            j.update(
                postStatus=status,
                note=receipts.describe(status, j.get("visibility")),
                checked=stamp(),
            )
        return j["note"]

    def check_accounts(self, accounts):
        good = 0
        for i, a in enumerate(accounts):
            self.check()
            self.step(f"{i + 1}/{len(accounts)} · 正在核对 @{a['handle']}")
            try:
                with browser.chrome(self.profile(a["id"])) as ctx:
                    options = browser.confirm_owner(
                        ctx, a["handle"], self.check, self.step
                    )
                with self.lock:
                    a.update(time=stamp(), issue="")
                    self.set_audiences(a, options, "profile")
                good += 1
            except Stopped:
                raise
            except Exception as e:  # noqa: BLE001 - one failed profile must not hide other checks
                with self.lock:
                    a["issue"] = failure_reason(e, "检查登录")
            self.state(save=True)
        return f"已确认 {good} 个账号" + (
            f"，还有 {len(accounts) - good} 个需要处理。"
            if good < len(accounts)
            else "。"
        )

    def batch(self, items, auto_confirm=True):
        submitted = failed = 0
        with ExitStack() as stack:
            current = None
            for index, j in enumerate(items):
                self.check()
                with self.lock:
                    self.prompt = None
                    self.active_id = j["id"]
                    j.update(status="working", time=stamp(), startedAt=planner.now())
                    self.state(save=True)

                stage = "准备发布"

                def update(msg, prompt=None, index=index, j=j):
                    nonlocal stage
                    stage = msg.removeprefix("正在")
                    with self.lock:
                        # Keep only whitelisted action codes and timestamps, never
                        # the dialog text or classifier output.
                        if prompt and prompt.get("mode") in (
                            "tour",
                            "wait",
                            "auto",
                            "manual",
                        ):
                            actions = j.setdefault("promptActions", [])
                            if not actions or actions[-1]["mode"] != prompt["mode"]:
                                actions.append(
                                    {"mode": prompt["mode"], "time": stamp()}
                                )
                                del actions[:-12]
                        if j["status"] == "committed" and j["note"] != msg:
                            if "请在 Chrome" in j["note"]:
                                remember(j)
                            j.update(note=msg, time=stamp())
                            self.persist()
                        self.step(
                            f"{j.get('schedule', {}).get('index', index) + 1}/{j.get('schedule', {}).get('total', len(items))} · @{j['handle']} · {msg}",
                            prompt,
                        )

                def commit(j=j, update=update):
                    with self.lock:
                        self.check()
                        j.update(
                            status="committed",
                            time=stamp(),
                            committedAt=planner.now(),
                            note="正在点击发布按钮",
                        )
                        self.persist()
                        update("正在点击发布按钮")

                def accepted(message, j=j):
                    with self.lock:
                        require(j["status"] == "committed", "未进入提交步骤。")
                        j.update(status="submitted", note=message, time=stamp())
                        self.state(save=True)

                def baseline(snapshot, j=j):
                    marker = receipts.compact(snapshot)
                    if marker:
                        with self.lock:
                            j["before"] = marker

                def audiences(options, source="studio", j=j):
                    with self.lock:
                        self.set_audiences(self.account(j["account"]), options, source)

                update.audiences = audiences
                update.auto_confirm = auto_confirm
                update.assist = update
                update.baseline = baseline
                update.accepted = accepted
                try:
                    update("核对本地文件")
                    if j.get("schedule"):
                        self.verify_reservation(j)
                    require(
                        digest(j["path"]) == j["hash"],
                        "源文件已变化，未发送。请移除后重新导入。",
                    )
                    if current != j["account"]:
                        stack.close()
                        update("启动专用 Chrome 窗口")
                        ctx = stack.enter_context(
                            browser.chrome(self.profile(j["account"]))
                        )
                        current = j["account"]
                    self.check()
                    result = browser.publish(ctx, j, update, self.check, commit)
                    require(
                        j["status"] in ("committed", "submitted") and result,
                        "没有收到提交确认。",
                    )
                    plan = j.get("schedule", {})
                    if (
                        plan.get("timed")
                        and isinstance(result, dict)
                        and result["postStatus"] in ("review", "submitted")
                    ):
                        # Keep the ID even if a user stops or closes Chrome while
                        # waiting. This operation has no way to click Post again.
                        with self.lock:
                            note = self.capture_link(j, result)
                            j.update(status="submitted", note=note)
                            self.state(save=True)
                        result = browser.follow_review(ctx, j, update, self.check)
                        if result["postStatus"] != j["postStatus"]:
                            with self.lock:
                                remember(j)
                    with self.lock:
                        if isinstance(result, dict):
                            result = self.capture_link(j, result)
                        if j["status"] == "committed":
                            j.update(time=stamp())
                        j.update(
                            status="submitted", note=result, finishedAt=planner.now()
                        )
                        self.account(j["account"]).update(time=stamp(), issue="")
                        self.persist()
                        self.release_copy(j)
                        self.state()
                    submitted += 1
                    if receipts.broader(j.get("postStatus"), j.get("visibility")):
                        return "Studio 显示的可见范围大于预期，已停止批次。请立即检查该作品。"
                    if (
                        plan.get("timed")
                        and plan["index"] + 1 < plan["total"]
                        and (
                            not j.get("postId")
                            or j.get("postStatus") != j["visibility"]
                        )
                    ):
                        return "已收到提交回执，尚未核实可见范围。请先核对记录，余下任务已暂停。"
                except Stopped:
                    raise
                except Exception as e:  # noqa: BLE001 - even unexpected errors must preserve submission state
                    if j["status"] == "submitted":
                        self.persist()
                        self.release_copy(j)
                        self.state()
                        return "已收到提交回执，核对作品时中断。请在发布记录查看。"
                    why = failure_reason(e, stage)
                    with self.lock:
                        uncertain = j["status"] == "committed"
                        if uncertain:
                            remember(j)
                            why += " 请先到 Studio 核对，切勿直接重发。"
                        else:
                            j.pop("before", None)
                        j.update(
                            status="uncertain" if uncertain else "failed",
                            note=why,
                            time=stamp(),
                        )
                        self.state(save=True)
                    if uncertain:
                        return "有一条提交待核对，余下任务已暂停。请查看发布记录。"
                    failed += 1
                    if isinstance(e, PauseBatch):
                        return (
                            "发布前仍有提示或检查未完成，已暂停余下任务。本条未提交。"
                        )
                    if any(
                        word in why
                        for word in (
                            "登录",
                            "账号已变化",
                            "分配目标",
                            "安全验证",
                            "过于频繁",
                            "已拦截",
                            "登录状态",
                        )
                    ):
                        self.account(j["account"])["issue"] = why
                        return "账号需要处理，余下任务已暂停。"
                    stack.close()
                    current = None
                    if self.stop.is_set():
                        raise Stopped()
        self.segment_completed = not failed
        return f"批次结束 · 已提交 {submitted} 条，失败 {failed} 条"
