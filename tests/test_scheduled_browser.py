"""From a local File input through two separate, network-isolated Studio pages."""

import hashlib
import html
import json
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import browser
from playwright.sync_api import expect, sync_playwright
from queue_store import stamp, uid
from test_engine import FORM, TOUR
from test_web import SAMPLES


def fake_account(handle, private):
    return {
        "id": uid(),
        "handle": handle,
        "time": stamp(),
        "audiences": ["followers" if private else "everyone", "friends", "only_you"],
    }


def profile_page(handle, private):
    user = {"uniqueId": handle, "privateAccount": private}
    data = {"__DEFAULT_SCOPE__": {"webapp.user-detail": {"userInfo": {"user": user}}}}
    return (
        f'<a data-e2e="nav-profile" href="/@{handle}">Profile</a>'
        f'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{json.dumps(data)}</script>'
    )


def content_page(handle, sink):
    jobs = [j for j in sink if j["handle"] == handle]
    return f"<h1>Posts {len(jobs)}</h1>" + (
        "No posts yet"
        if not jobs
        else "".join(
            f"<article><div>00:0{7 if j['filename'] == 'sea.mp4' else 6}</div>"
            f'<a href="https://www.tiktok.com/@{handle}/video/{j["vid"]}">{html.escape(j["caption"])}</a>'
            f"<div>Dec 10</div><div>{j['scope']}</div><div>0</div></article>"
            for j in reversed(jobs)
        )
    )


def upload_page(private):
    prefix = FORM.split("document.querySelector('#again').onclick=")[0]
    if private:
        prefix = prefix.replace(">Everyone</button>", ">Only you</button>").replace(
            "hidden>Only you</div>", "hidden>Followers</div>"
        )
    # Exercise one explicit acknowledgement and one redirect without a toast.
    return (
        prefix
        + """document.querySelector('#again').onclick=async()=>{
    document.querySelector('#final-dialog').hidden=true;
    const file=document.querySelector('input').files[0];
    const hash=await crypto.subtle.digest("SHA-256",await file.arrayBuffer());
    const n=await window.posted({caption:document.querySelector('[contenteditable]').innerText,
       scope:document.querySelector('#value').innerText,filename:file.name,
       digest:Array.from(new Uint8Array(hash)).map(b=>b.toString(16).padStart(2,'0')).join('')});
    if(n%2) document.querySelector('#response').innerText="Video published";
    setTimeout(()=>location.assign('/tiktokstudio/content?lang=en'),n%2?350:10);
    };</script>"""
        + TOUR
    )


def studio_factory(desk, sink):
    @contextmanager
    def chrome(profile):
        assert profile.parent == desk.home / "Profiles"
        account = desk.account(profile.name)
        name = account["handle"]
        private = "followers" in account["audiences"]

        def save(row):
            n = len(sink) + 1
            sink.append({**row, "handle": name, "vid": str(7777777777777777770 + n)})
            return n

        def intercepted(route):
            url = route.request.url
            if url == browser.CONTENT:
                body = content_page(name, sink)
                if (
                    len(sink) == 1
                    and sink[0]["handle"] == name
                    and not sink[0].get("firstRead")
                ):
                    sink[0]["firstRead"] = True
                    body = body.replace(
                        "<div>Only you</div>", "<div>Under review</div>"
                    )
            elif url == browser.UPLOAD:
                body = upload_page(private)
            elif url.startswith(browser.BASE + "/@"):
                body = profile_page(name, private)
            else:
                return route.abort()
            route.fulfill(status=200, content_type="text/html;charset=utf-8", body=body)

        with sync_playwright() as pw:
            ctx = pw.chromium.launch_persistent_context(
                str(profile),
                channel="chrome",
                headless=True,
                service_workers="block",
                accept_downloads=False,
            )
            ctx.route("**/*", intercepted)
            ctx.expose_function("posted", save)
            try:
                yield ctx
            finally:
                ctx.close()

    return chrome


def add_accounts(service, ui):
    desk = service.desk
    desk.accounts = [
        fake_account("coast.studio", False),
        fake_account("slow.day", True),
    ]
    desk.state(save=True)
    ui.reload()
    expect(ui.locator("#emptyDrop")).to_be_visible()


def distribute(ui, files):
    ui.set_input_files("#files", [str(f) for f in files])
    expect(ui.locator(".line")).to_have_count(len(files))
    ui.locator("#tools [data-act=distribute]").click()
    for box in ui.locator("[data-field=targetAccount]").all():
        box.check()
    scopes = ui.locator("[data-field=targetScope]")
    assert scopes.first.locator("option[value=followers]").count() == 0
    assert scopes.last.locator("option[value=everyone]").count() == 0
    scopes.first.select_option("only_you")
    scopes.last.select_option("followers")
    ui.locator("[data-act=confirm]").click()
    expect(ui.locator(".line .ready")).to_have_count(len(files) * 2)
    assert ui.locator("[data-field=bulkVisibility] option").count() == 3


def schedule(ui, start, gap):
    ui.locator("#tools [data-act=timing]").click()
    ui.locator("input[value=later]").check()
    ui.locator("#publishAt").fill(
        datetime.fromtimestamp(start).isoformat(timespec="seconds")
    )
    ui.locator("#gapUnit").select_option("1")
    ui.locator("#gap").fill(str(gap))
    ui.locator("[data-act=confirm]").click()
    expect(ui.locator(".timecell .timed").first).to_be_visible()
    ui.locator("[data-act=review]").click()
    expect(ui.locator("#checkResult")).to_contain_text("检查通过")
    ui.locator("[data-act=confirm]").click()
    expect(ui.locator(".planned")).to_be_visible()


def test_cancel_reviewed_plan_returns_each_destination_without_upload(
    service, ui, monkeypatch
):
    add_accounts(service, ui)
    desk = service.desk
    sink = []
    monkeypatch.setattr(browser, "chrome", studio_factory(desk, sink))
    distribute(ui, [SAMPLES / "sea.mp4"])
    schedule(ui, int(time.time()) + 600, 60)
    expect(ui.locator(".line .scheduled")).to_have_count(2)
    ui.reload()
    expect(ui.locator(".planned")).to_contain_text("等待发布 2 条")
    ui.locator("[data-act=cancelPlan]").click()
    ui.locator("[data-act=confirm]").click()
    expect(ui.locator(".line .ready")).to_have_count(2)
    assert not sink and not desk.busy
    assert all("schedule" not in j and Path(j["path"]).exists() for j in desk.jobs)


def test_browser_multi_video_multi_account_with_tab_closed(service, ui, monkeypatch):
    add_accounts(service, ui)
    d = service.desk
    files = [SAMPLES / "sea.mp4", SAMPLES / "fields.mp4"]
    sink = []
    monkeypatch.setattr(browser, "chrome", studio_factory(d, sink))
    distribute(ui, files)
    ui.locator("textarea").nth(1).fill("只给粉丝的另一段文案")
    ui.locator("textarea").nth(1).blur()
    expect(ui.locator("#doneTime")).to_have_text("已保存")
    monkeypatch.setattr(browser, "REVIEW_DELAYS", (0.4, 1))
    start = int(time.time()) + 6
    schedule(ui, start, 2)
    assert not d.busy and all(j["status"] == "scheduled" for j in d.jobs)
    assert not sink
    ui.close()
    end = time.monotonic() + 95
    while time.monotonic() < end:
        view = d.snapshot()
        if not view["busy"] and all(j["status"] != "scheduled" for j in view["jobs"]):
            break
        time.sleep(0.12)
    assert not d.busy and len(sink) == 4, [(j["status"], j["note"]) for j in d.jobs]
    assert sink[0]["firstRead"] and any(
        "审核" in e["note"] for e in d.jobs[0]["history"]
    )
    assert [j["handle"] for j in sink] == ["coast.studio", "slow.day"] * 2
    assert [j["scope"] for j in sink] == ["Only you", "Followers"] * 2
    assert [j["filename"] for j in sink] == ["sea.mp4"] * 2 + ["fields.mp4"] * 2
    assert [j["caption"] for j in sink] == [
        "sea",
        "只给粉丝的另一段文案",
        "fields",
        "fields",
    ]
    for n, row in enumerate(sink):
        job = d.jobs[n]
        assert row["digest"] == hashlib.sha256(files[n // 2].read_bytes()).hexdigest()
        assert job["postStatus"] == job["visibility"] and job["postId"] == row["vid"]
        assert job["status"] == "submitted" and not Path(job["path"]).exists()
        assert job["startedAt"] >= (start if not n else d.jobs[n - 1]["finishedAt"] + 2)
        assert "auto" in {step["mode"] for step in job["promptActions"]}
    assert all(f.exists() for f in files)
    assert len({j["vid"] for j in sink}) == 4
