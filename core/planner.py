"""Local reservations. Only the service can start a reviewed batch, never a tab."""

import time
import uuid

from vendor.studio_form import LABELS, StudioError

GRACE = 120
MAX_GAP = 7 * 24 * 3600
MAX_DATE = 253402300799
TIMING = ("publishAt", "interval")


def now():
    return time.time()


def validate(row):
    for key, limit in (("publishAt", MAX_DATE), ("interval", MAX_GAP)):
        value = row.get(key, 0)
        if type(value) is not int or not 0 <= value <= limit:
            raise StudioError("请检查发布时间，间隔应为 0 秒到 7 天。")


def supports(account, scope):
    return scope in LABELS and scope in (account.get("audiences") or LABELS)


def problem(job, account, clock=None):
    if not supports(account, job.get("visibility")):
        return "请按这个账号可用的范围重新选择可见范围。"
    at = job.get("publishAt", 0)
    if at and at <= (now() if clock is None else clock):
        return "计划时间已过，请重新选择时间或改为立即发布。"
    return ""


def estimate(items, clock, after_previous=False):
    due = clock
    for index, job in enumerate(items):
        gap = job.get("interval", 0) if index or after_previous else 0
        due = max(due + gap, job.get("publishAt", 0))
        yield due


def reserve(items, reviews, auto, clock):
    group = uuid.uuid4().hex
    timed = any(j.get(key) for j in items for key in TIMING)
    for n, (job, review, due) in enumerate(
        zip(items, reviews, estimate(items, clock), strict=True)
    ):
        job.update(
            status="scheduled",
            note="",
            handle=review["handle"],
            schedule={
                "id": group,
                "index": n,
                "total": len(items),
                "due": due,
                "timed": timed,
                "review": review,
                "digest": job["hash"],
                "autoConfirm": auto,
            },
        )
    return group


def waiting(jobs, group=None):
    return sorted(
        (
            j
            for j in jobs
            if j["status"] == "scheduled"
            and (group is None or j["schedule"]["id"] == group)
        ),
        key=lambda j: (j["schedule"]["due"], j["schedule"]["index"]),
    )


def release(items, reason):
    for j in items:
        j.pop("schedule", None)
        j.update(status="draft", handle="", note=reason)
        for key in TIMING:
            j.pop(key, None)


def recover(jobs):
    # An abrupt exit may occur after accepting a receipt but before saving
    # the next execution time. Never resume that incomplete transaction.
    interrupted = set()
    for j in jobs:
        if j["status"] != "scheduled":
            plan = j.pop("schedule", None)
            if plan:
                interrupted.add(plan["id"])
    for job in jobs:
        if job["status"] == "scheduled":
            plan = job.get("schedule") or {}
            if not plan.get("id") or plan["id"] in interrupted:
                release([job], "上次批次中断，未自动续发，请重新确认。")
    for head in waiting(jobs):
        if (
            head["status"] == "scheduled"
            and head["schedule"].get("due", 0) < now() - GRACE
        ):
            release(
                waiting(jobs, head["schedule"]["id"]),
                "已错过计划时间，未补发。请重新安排。",
            )


def finish(jobs, segment, completed):
    group = segment[0]["schedule"]["id"]
    for job in segment:
        job.pop("schedule", None)
    rest = waiting(jobs, group)
    if not completed:
        release(rest, "批次已暂停，本条未提交。请确认前一条结果后重新安排。")
    elif rest:
        # Count the gap from actual completion, including any interaction or
        # receipt verification. A slow upload must never cause a burst.
        for job, due in zip(
            rest, estimate(rest, now(), after_previous=True), strict=True
        ):
            job["schedule"]["due"] = due
    return len(rest)


def segment(items, clock):
    ready = []
    for job in items:
        if job["schedule"]["due"] > clock or (ready and job.get("interval")):
            break
        ready.append(job)
    return ready
