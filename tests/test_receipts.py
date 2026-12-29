"""Receipt handling for synthetic, offline Studio pages."""

from contextlib import nullcontext
from pathlib import Path

import browser
import pytest
import receipts
from playwright.sync_api import sync_playwright
from queue_store import Desk, StudioError, digest, stamp, uid
from server import ROOT

ID = "1" * 19
NEXT = "2" * 19
OTHER = "3" * 19
JOB = {"caption": "我看过的海 #trip", "handle": "example", "duration": 7}
LINK = f"https://www.tiktok.com/@example/video/{NEXT}"


@pytest.fixture
def content_page():
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        page = b.new_page(service_workers="block")
        page.route(
            "**/*",
            lambda r: r.fulfill(
                status=200,
                content_type="text/html;charset=utf-8",
                body="<p>Posts 0</p><p>No posts yet</p>",
            ),
        )
        page.goto(browser.CONTENT)
        yield page
        b.close()


def row(
    vid=NEXT,
    caption=JOB["caption"],
    duration="00:07",
    visibility="Everyone",
    handle="example",
    host="www.tiktok.com",
):
    return f'<article><div>{duration}</div><a href="https://{host}/@{handle}/video/{vid}?lang=en">{caption}</a><small>Dec 10</small><div>{visibility}</div><div>0</div></article>'


def test_content_check_matches_one_unique_new_id(content_page):
    page = content_page
    none = receipts.read(page, "example")
    assert none.count == 0 and not none.rows
    page.set_content("<h2>Posts 1</h2>" + row())
    after = receipts.read(page, "example")
    assert receipts.match(JOB, none, after) == {
        "postId": NEXT,
        "postStatus": "everyone",
    }
    assert not receipts.match(JOB, after, after)
    assert not receipts.match({**JOB, "caption": "another"}, none, after)
    assert not receipts.match({**JOB, "duration": 30}, none, after)
    page.set_content("<h2>Posts 2</h2>" + row(OTHER) + row())
    assert receipts.match(JOB, after, receipts.read(page, "example"))["postId"] == OTHER
    assert not receipts.match(JOB, none, receipts.read(page, "example"))
    page.set_content(
        "<h2>Posts 1</h2>" + row(handle="another") + row(host="other.example")
    )
    assert not receipts.read(page, "example")
    page.set_content("<h2>Posts 1</h2>" + row(visibility="Under review"))
    assert receipts.read(page, "example").rows[NEXT]["status"] == "review"
    page.set_content(
        "<h2>Posts 1</h2>" + row(caption="Everyone", visibility="Only you")
    )
    assert receipts.read(page, "example").rows[NEXT]["status"] == "only_you"


def test_strict_receipt_fields():
    assert receipts.canonical("example", NEXT) == LINK
    for handle, vid in [
        ("other/account", NEXT),
        ("abc?", NEXT),
        ("x", 0),
        ("x", "1"),
        ("x", NEXT + "?"),
        ("x", NEXT + "#fragment"),
        ("", ID),
    ]:
        assert not receipts.canonical(handle, vid)
    assert not receipts.restore({"count": 1, "ids": []})
    assert not receipts.restore({"count": 0, "ids": ["bad"]})
    assert not receipts.restore({"count": 1, "ids": ["../../etc"]})
    assert not receipts.restore({"count": True, "ids": []})
    before = receipts.Snapshot(1, {ID: {"caption": "old caption"}})
    marker = receipts.compact(before)
    assert marker == {"count": 1, "ids": [ID]}
    assert not "caption" in str(marker)
    assert receipts.restore(marker).count == 1
    assert receipts.visible_class(["Only me", "Under review"]) == "review"
    assert receipts.visible_class(["removed", "public"]) == "removed"


def test_interruption_link_recovered_only_by_read(tmp_path, monkeypatch):
    d = Desk(tmp_path, lambda _: None)
    acct = {"id": uid(), "handle": JOB["handle"]}
    d.accounts.append(acct)
    token = uid()
    folder = d.media / token
    folder.mkdir()
    source = ROOT / "assets" / "sea.mp4"
    media = folder / source.name
    media.write_bytes(source.read_bytes())
    j = {
        **JOB,
        "account": acct["id"],
        "id": token,
        "status": "draft",
        "path": str(media),
        "managed": True,
        "time": stamp(),
        "size": media.stat().st_size,
        "hash": digest(media),
        "name": media.name,
        "visibility": "everyone",
        "note": "",
    }
    d.jobs.append(j)
    submitted = []

    def attempt(_, job, step, check, commit):
        step.baseline(
            receipts.Snapshot(1, {ID: {"caption": "private unrelated caption"}})
        )
        commit()
        submitted.append(job["id"])
        raise StudioError("未看到网页回执")

    monkeypatch.setattr(browser, "chrome", lambda p: nullcontext(object()))
    monkeypatch.setattr(browser, "publish", attempt)
    d.dispatch({"op": "publish", "ids": [token], "review": [d.manifest(j)]})
    d.worker.join(4)
    assert j["status"] == "uncertain" and media.exists()
    assert "private unrelated" not in d.db.read_text(encoding="utf-8")
    d = Desk(tmp_path, lambda _: None)
    assert (
        d.snapshot()["jobs"][0]["canMatch"] and "before" not in d.snapshot()["jobs"][0]
    )
    assert j["before"] == {"count": 1, "ids": [ID]}
    monkeypatch.setattr(browser, "confirm_owner", lambda *args: None)
    monkeypatch.setattr(browser, "studio_snapshot", lambda *args: None)
    d.dispatch({"op": "receipt", "id": token})
    d.worker.join(4)
    assert d.jobs[0]["status"] == "uncertain" and media.exists()
    row = {
        "vid": NEXT,
        "caption": JOB["caption"],
        "duration": 7,
        "status": "review",
        "lines": [],
    }
    monkeypatch.setattr(
        browser,
        "studio_snapshot",
        lambda *args: receipts.Snapshot(2, {ID: None, NEXT: row}),
    )
    d.dispatch({"op": "receipt", "id": token})
    d.worker.join(4)
    assert not media.exists() and d.jobs[0]["status"] == "submitted"
    assert d.jobs[0]["postStatus"] == "review" and not d.jobs[0].get("before")
    assert d.snapshot()["jobs"][0]["url"] == LINK
    assert submitted == [token]


def test_legacy_confirmed_status_survives_upgrade(tmp_path):
    d = Desk(tmp_path, lambda _: None)
    src = ROOT / "assets" / "train.mp4"
    d.jobs.append(
        {
            **JOB,
            "name": src.name,
            "id": uid(),
            "account": uid(),
            "hash": digest(src),
            "path": str(src),
            "status": "submitted",
            "note": f"Studio 显示所有人。作品 ID {NEXT}。",
        }
    )
    d.persist()
    d = Desk(tmp_path, lambda _: None)
    job = d.snapshot()["jobs"][0]
    assert job["postStatus"] == "everyone" and job["url"] == LINK
    assert Path(d.jobs[0]["path"]).exists()


def test_slow_studio_counter_cannot_look_like_an_empty_account(content_page):
    page = content_page
    page.set_content("<h2>Posts 0</h2>" + row())
    assert receipts.read(page, "example") is None
    page.evaluate(
        "setTimeout(()=>document.querySelector('h2').textContent='Posts 1',300)"
    )
    ready = receipts.inspect(page, "example", 3)
    assert ready.count == 1 and NEXT in ready.rows
