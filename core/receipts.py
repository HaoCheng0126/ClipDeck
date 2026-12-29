"""Only use visible Studio rows with a matching account + post URL.

A baseline and exact caption/length match are deliberately required if a toast
was missed. Never pick the first post just because the browser redirected.
"""

import re
import time
from dataclasses import dataclass
from urllib.parse import quote

from playwright.sync_api import Error

ID = re.compile(r"[1-9][0-9]{12,21}")
PROFILE = re.compile(r"[\w.]{1,50}")
PATHS = {"/tiktokstudio/content", "/creator-center/content"}


def canonical(handle, vid):
    if (
        not isinstance(handle, str)
        or not PROFILE.fullmatch(handle)
        or not isinstance(vid, str)
        or not ID.fullmatch(vid)
    ):
        return ""
    return f"https://www.tiktok.com/@{quote(handle, safe='.')}/video/{vid}"


def visible_class(lines):
    tags = {s.strip().casefold() for s in lines}
    for code, names in (
        (
            "review",
            (
                "content under review",
                "under review",
                "processing",
                "审核中",
                "内容审核中",
                "正在审核",
                "处理中",
                "審核中",
            ),
        ),
        ("removed", ("removed", "post removed", "content removed", "已移除", "已删除")),
        (
            "only_you",
            (
                "only me",
                "only you",
                "private",
                "仅自己",
                "仅自己可见",
                "只有我",
                "僅自己",
            ),
        ),
        (
            "followers",
            ("followers", "your followers", "粉丝", "粉絲", "关注者", "追蹤者"),
        ),
        ("friends", ("friends", "好友", "朋友", "互关好友")),
        ("everyone", ("everyone", "public", "所有人", "公开", "公開")),
    ):
        if set(names) & tags:
            return code
    return "submitted"


@dataclass(frozen=True)
class Snapshot:
    count: int | None
    rows: dict


def compact(snapshot):
    """Persist just the pre-post count and IDs. Do not retain unrelated captions."""
    if not snapshot or snapshot.count is None:
        return None
    if snapshot.count < len(snapshot.rows) or (
        snapshot.count > 0 and not snapshot.rows
    ):
        return None
    if not all(isinstance(k, str) and ID.fullmatch(k) for k in snapshot.rows):
        return None
    return {"count": snapshot.count, "ids": list(snapshot.rows)}


def restore(data):
    if not isinstance(data, dict) or type(data.get("count")) is not int:
        return None
    ids = data.get("ids")
    if (
        not isinstance(ids, list)
        or len(ids) > 100
        or not all(isinstance(k, str) and ID.fullmatch(k) for k in ids)
    ):
        return None
    snapshot = Snapshot(data["count"], dict.fromkeys(ids))
    return snapshot if compact(snapshot) else None


def read(page, handle):
    from vendor.studio_form import _studio_path

    if _studio_path(page) not in PATHS:
        return None
    # The link sometimes covers only the thumbnail. Keep the nearest wrapper
    # with exactly one distinct post, without reading other page data.
    payload = page.evaluate(
        r"""h => {
      const lines = (document.body?.innerText || '').split('\n').map(s=>s.trim());
      const num = lines.map(s=>s.match(/^(?:Posts|作品|貼文|帖子)\s*[(（]?([0-9]+)[)）]?$/i)).find(Boolean);
      const empty=lines.some(s=>/^(No posts yet|暂无作品|還沒有作品)$/i.test(s));
      const idOf = a => {
        if (a.origin !== 'https://www.tiktok.com' && a.origin !== 'https://tiktok.com') return '';
        const m=a.pathname.match(/^\/@([^/]+)\/video\/([1-9]\d{12,21})\/?$/);
        if (!m) return '';
        try {return decodeURIComponent(m[1]).toLowerCase()===h.toLowerCase()?m[2]:''}catch{return ''}
      };
      const matches=[...document.querySelectorAll('a[href*="/video/"]')].filter(a=>a.getClientRects().length && idOf(a));
      let rows = [];
      for (const a of matches.slice(0,100)) {
        let box=a, text='', desc=a.innerText?.trim()||'';
        if (!desc) desc=a.querySelector('img')?.alt||'';
        for(let i=0;i<9 && box && box!==document.body;i++,box=box.parentElement){
          const links = new Set([...box.querySelectorAll('a[href*="/video/"]')].map(idOf).filter(Boolean));
          if(links.size>1) break;
          const t=box.innerText||'';
          if (t.length>4700 || /^Posts\s+\d+\s*$/im.test(t))break;
          text=t;
          if(/^(Everyone|Only me|Only you|Friends|Followers|Your followers|Public|所有人|公开|仅自己|只有我|朋友|好友|粉丝|粉絲|关注者|追蹤者)\s*$/im.test(text) &&
            /^\d{1,2}:\d{2}(:\d{2})?\s*$/m.test(text)) break;
        }
        rows.push([idOf(a),text,desc]);
      }
      return [num ? Number(num[1]):null,empty,rows];
    }""",
        handle,
    )
    n, empty, values = payload
    if n == 0 and empty and not values:
        return Snapshot(0, {})
    rows = {}
    for vid, text, desc in values:
        if not canonical(handle, vid):
            continue
        lines = [s.strip() for s in text.splitlines() if s.strip()]
        sec = next((s for s in lines if re.fullmatch(r"\d{1,2}:\d\d(:\d\d)?", s)), None)
        duration = None
        if sec:
            duration = 0
            for v in sec.split(":"):
                duration = duration * 60 + int(v)
        # Do not mistake a title or a duration for an actual visibility label.
        meta = [s for s in lines if s != desc]
        if sec and sec in meta:
            meta = meta[meta.index(sec) + 1 :]
            if meta and not desc:
                meta = meta[1:]
        item = {
            "vid": vid,
            "status": visible_class(meta),
            "duration": duration,
            "caption": desc,
            "lines": lines,
        }
        if vid not in rows or len(rows[vid]["lines"]) < len(lines):
            rows[vid] = item
    # The rows often render a second before the tab count changes from zero.
    if not rows or (n is not None and n < len(rows)):
        return None
    return Snapshot(n, rows)


def clean(s):
    return " ".join(s.replace("\u200b", "").split())


def match(job, before, after):
    """Require a count increase, exactly one new ID and corroborating metadata."""
    if (
        not before
        or not after
        or before.count is None
        or (before.count > 0 and not before.rows)
        or after.count != before.count + 1
    ):
        return None
    added = after.rows.keys() - before.rows.keys()
    if len(added) != 1:
        return None
    item = after.rows[next(iter(added))]
    cap = clean(job["caption"])
    if not cap or not canonical(job["handle"], item["vid"]):
        return None
    if cap != clean(item["caption"]):
        lines = item["lines"]
        if (
            len(lines) < 2
            or not re.fullmatch(r"\d{1,2}:\d\d(:\d\d)?", lines[0])
            or cap != clean(lines[1])
        ):
            return None
    if (
        not job.get("duration")
        or item["duration"] is None
        or abs(job["duration"] - item["duration"]) > 1
    ):
        return None
    # Reject a match if the same ID already belonged to another job.
    return {"postId": item["vid"], "postStatus": item["status"]}


def inspect(page, handle, seconds, check=lambda: None, vid=""):
    until = time.monotonic() + seconds
    previous = None
    stable_since = None
    while time.monotonic() < until and not page.is_closed():
        check()
        try:
            snap = read(page, handle)
            now = time.monotonic()
            if snap and (not vid or vid in snap.rows):
                # On a real Studio page the count can lag behind rows, and
                # the whole empty state can be an initial loading placeholder.
                signature = (
                    snap.count,
                    tuple((k, v["status"]) for k, v in snap.rows.items()),
                )
                if previous != signature or stable_since is None:
                    previous = signature
                    stable_since = now
                elif now - stable_since >= (1.8 if not snap.rows else 0.5):
                    return snap
            else:
                previous = stable_since = None
            page.wait_for_timeout(300)
        except Error:
            if page.is_closed():
                break
            previous = stable_since = None
            time.sleep(0.2)
    return None


def broader(status, requested):
    rank = {"only_you": 0, "friends": 1, "followers": 2, "everyone": 3}
    return status in rank and requested in rank and rank[status] > rank[requested]


def describe(status, requested=None):
    if broader(status, requested):
        audience = {
            "everyone": "所有人",
            "followers": "粉丝",
            "friends": "好友",
            "only_you": "仅自己",
        }
        return f"请立即检查。设置为{audience[requested]}，Studio 显示{audience[status]}可见。"
    return {
        "review": "TikTok 正在审核，审核期间可见范围可能暂时变化。",
        "everyone": "Studio 显示所有人可见。",
        "only_you": "Studio 显示仅自己可见。",
        "friends": "Studio 显示好友可见。",
        "followers": "Studio 显示粉丝可见。",
        "removed": "Studio 已标记为移除。请查看平台通知。",
    }.get(status, "Studio 已收录作品，最终状态以平台为准。")
