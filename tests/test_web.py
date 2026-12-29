"""Local HTTP, streaming, review and browser integration. No live TikTok requests."""

import base64
import io
import json
import struct
import threading
from http.client import HTTPConnection
from pathlib import Path

import browser
import pytest
import storage
from playwright.sync_api import expect, sync_playwright
from queue_store import Desk, StudioError, uid
from server import ROOT, WebServer, preflight

SAMPLES = ROOT / "assets"


def bundle(name="片段 & 样片.mp4", asset="sea", **fields):
    meta = {
        "name": name,
        "width": 450,
        "height": 800,
        "duration": 7,
        "jpg": base64.b64encode((SAMPLES / f"{asset}.jpg").read_bytes()).decode(),
        **fields,
    }
    raw = json.dumps(meta).encode()
    return struct.pack(">I", len(raw)) + raw + (SAMPLES / f"{asset}.mp4").read_bytes()


def upload(desk, *args, **kwargs):
    data = bundle(*args, **kwargs)
    return storage.stream_media(desk, io.BytesIO(data), len(data))


@pytest.fixture()
def service(tmp_path):
    server = WebServer(tmp_path, 0)
    worker = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        worker.join(3)


def call(server, path="/api/state", payload=None, *, headers=None, method=None):
    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    h = {
        "X-ClipDeck": server.secret,
        "Origin": server.origin,
        "Sec-Fetch-Site": "same-origin",
    }
    data = None
    if isinstance(payload, bytes):
        h["Content-Type"] = "application/octet-stream"
        data = payload
    elif payload is not None:
        h["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    h.update(headers or {})
    conn.request(method or ("POST" if data else "GET"), path, data, h)
    res = conn.getresponse()
    content = res.read()
    if res.headers.get_content_type() == "application/json" and content:
        content = json.loads(content)
    conn.close()
    return res.status, content, res.headers


def test_http_scope_and_single_writer(service):
    assert service.server_address[0] == "127.0.0.1"
    with pytest.raises(RuntimeError):
        WebServer(service.home, 0)
    status, markup, headers = call(service, "/")
    assert (
        status == 200
        and service.secret in markup.decode()
        and service.media_key in markup.decode()
    )
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert headers["Cache-Control"] == "no-store"
    assert call(service, "/health")[1]["app"] == "ClipDeck"
    for field, value in (
        ("Host", "unrelated.example"),
        ("Origin", "https://unrelated.example"),
        ("X-ClipDeck", "other"),
        ("Sec-Fetch-Site", "cross-site"),
    ):
        assert call(service, headers={field: value})[0] == 403
        assert (
            call(service, "/api/action", {"op": "login"}, headers={field: value})[0]
            == 403
        )
    assert not service.desk.busy
    for path in [
        "/../queue.json",
        "/assets/../app.js",
        "/assets/%2e%2e/app.js",
        "/core/server.py",
        "/web/assets/fields.jpg",
        "/data:",
        "//../queue.json",
    ]:
        assert call(service, path)[0] == 404
    for op in ("import", "preview", "thumb", "shell"):
        res = call(service, "/api/action", {"op": op, "paths": ["/arbitrary"]})
        assert res[0] == 409


def test_range_and_redacted_snapshot(service):
    data = bundle()
    status, obj, _ = call(service, "/api/import", data)
    assert status == 200
    job = obj["state"]["jobs"][0]
    assert not {"path", "hash"} & set(job)
    assert str(service.home) not in str(obj)
    vid = job["id"]
    assert job["caption"] == "片段 & 样片"
    path = f"/m/{service.media_key}/video/{vid}"
    blob = (SAMPLES / "sea.mp4").read_bytes()
    assert call(service, path, method="HEAD")[2]["Content-Length"] == str(len(blob))
    status, chunk, headers = call(service, path, headers={"Range": "bytes=0-79"})
    assert (
        status == 206
        and chunk == blob[:80]
        and headers["Content-Range"] == f"bytes 0-79/{len(blob)}"
    )
    assert call(service, path, headers={"Range": "bytes=-64"})[1] == blob[-64:]
    assert call(service, path, headers={"Range": "bytes=99999999-"})[0] == 416
    assert call(service, path.replace(service.media_key, "b" * 32))[0] == 403
    assert call(service, path, headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert (
        call(service, path.replace("/video/", "/thumb/"))[1]
        == (SAMPLES / "sea.jpg").read_bytes()
    )
    assert call(service, headers={"X-Clip-Version": str(obj["state"]["version"])})[
        1
    ] == {"state": None}
    assert call(service, "/api/import", data)[0] == 409
    rev = obj["state"]["revision"]
    req = {
        "op": "edit",
        "ids": [vid],
        "revision": rev,
        "changes": {"caption": "已保存"},
    }
    assert call(service, "/api/action", req)[0] == 200
    assert (
        call(service, "/api/action", {**req, "changes": {"caption": "旧窗口"}})[0]
        == 409
    )
    assert service.desk.jobs[0]["caption"] == "已保存"
    assert (
        call(service, "/api/preflight", {"ids": [vid]})[1]["issues"][vid]
        == "请选择发布账号"
    )


@pytest.mark.parametrize(
    "name",
    [
        "../demo.mp4",
        "C:\\outside.mp4",
        "file.jpg",
        "..mp4",
        "aux.mp4",
        "x\u202e.txt.mp4",
        "a/b.mov",
    ],
)
def test_reject_unsafe_filenames(tmp_path, name):
    d = Desk(tmp_path, lambda _: None)
    with pytest.raises(StudioError):
        upload(d, name)
    assert not d.jobs and not list(d.media.iterdir())


def test_interrupted_import_cleans_files(tmp_path):
    d = Desk(tmp_path, lambda _: None)
    data = bundle()
    for payload in (data[:5], data[:-1234], data[:-500000] + b"bad"):
        with pytest.raises((StudioError, ValueError)):
            storage.stream_media(d, io.BytesIO(payload), len(data))
        assert not d.jobs and not list(d.media.iterdir())
    with pytest.raises(StudioError):
        upload(d, width=-1)
    stale = d.media / uid()
    stale.mkdir()
    (stale / "bad.mp4").write_bytes(b"partial")
    innocent = d.media / "untouched"
    innocent.mkdir()
    storage.sweep(d)
    assert innocent.is_dir() and not stale.exists()


def test_relink_and_managed_cleanup(tmp_path):
    d = Desk(tmp_path, lambda _: None)
    id = upload(d)
    j = d.jobs[0]
    j["caption"] = "保留文案"
    original = Path(j["path"])
    with pytest.raises(StudioError):
        upload(d, "same.mp4", relink=id)
    original.unlink()
    with pytest.raises(StudioError):
        upload(d, "wrong.mp4", "train", relink=id)
    assert upload(d, "new.mp4", relink=id) == id
    assert j["caption"] == "保留文案"
    copy = Path(j["path"])
    assert copy.parent != original.parent and copy.exists()
    d.dispatch({"op": "remove", "ids": [id]})
    assert not copy.exists() and not list(d.thumbs.iterdir())


def test_marked_submission_and_uncertain_duplicate_blocked(tmp_path):
    d = Desk(tmp_path, lambda _: None)
    id = upload(d)
    a = {"id": uid(), "handle": "one"}
    b = {"id": uid(), "handle": "two"}
    d.accounts.extend([a, b])
    d.jobs[0].update(
        status="uncertain", account=a["id"], handle=a["handle"], visibility="everyone"
    )
    second = upload(d, "另存成新名字.mp4")
    j = d.jobs[1]
    j.update(account=a["id"], visibility="only_you")
    assert preflight(d, [second])["issues"][second]
    with pytest.raises(StudioError):
        d.dispatch({"op": "forget", "id": a["id"]})
    with pytest.raises(StudioError):
        d.dispatch({"op": "publish", "ids": [second], "review": [d.manifest(j)]})
    d.dispatch({"op": "resolve", "ids": [id], "posted": True})
    assert not Path(d.jobs[0]["path"]).exists()
    assert d.snapshot()["jobs"][1]["blocked"][a["id"]] == "submitted"
    j.update(account=b["id"])
    assert not preflight(d, [second])["issues"]
    Path(j["path"]).write_bytes(b"changed")
    assert "更改" in preflight(d, [second])["issues"][second]


def test_only_own_media_is_deleted(tmp_path):
    d = Desk(tmp_path, lambda _: None)
    src = tmp_path / "original.mp4"
    src.write_bytes(b"my file")
    d.release_copy({"id": uid(), "name": src.name, "path": str(src), "managed": True})
    assert src.read_bytes() == b"my file"


def test_preserve_explicit_confirmation_on_interruption(tmp_path, monkeypatch):
    d = Desk(tmp_path, lambda _: None)
    j_id = upload(d)
    a = {"id": uid(), "handle": "creator"}
    d.accounts.append(a)
    j = d.jobs[0]
    j.update(account=a["id"], visibility="only_you")
    from contextlib import nullcontext

    monkeypatch.setattr(browser, "chrome", lambda p: nullcontext(object()))

    def post(_, job, update, check, commit):
        commit()
        update.accepted("TikTok 网页已确认提交")
        raise RuntimeError("lost browser")

    monkeypatch.setattr(browser, "publish", post)
    d.dispatch({"op": "publish", "ids": [j_id], "review": [d.manifest(j)]})
    d.worker.join(5)
    assert j["status"] == "submitted"
    assert Desk(tmp_path, lambda _: None).jobs[0]["status"] == "submitted"


@pytest.fixture()
def ui(service):
    errors = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", headless=True)
        page = b.new_page(
            viewport={"width": 1200, "height": 780},
            service_workers="block",
            reduced_motion="reduce",
        )
        page.set_default_timeout(7500)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(
            "**/*",
            lambda r: (
                r.continue_()
                if r.request.url.startswith(service.origin + "/")
                else r.abort()
            ),
        )
        page.goto(service.origin + "/")
        expect(page.locator("[data-act=demo]").first).to_be_visible()
        yield page
        b.close()
    assert not errors


def test_empty_first_run_and_demo_isolation(service, ui):
    calls = []
    ui.on("request", lambda r: calls.append(r.url) if r.method == "POST" else None)
    ui.locator("[data-act=demo]").first.click()
    expect(ui.locator(".line")).to_have_count(3)
    ui.locator("[data-act=preview]").first.click()
    expect(ui.locator("dialog video")).to_have_js_property("videoWidth", 450)
    ui.keyboard.press("Escape")
    ui.locator("[data-act=round]").click()
    ui.locator("[data-field=roundMember]").first.uncheck()
    ui.locator("[data-act=confirm]").click()
    expect(ui.locator("[data-field=account]").first).to_have_value("demo-b")
    ui.locator("[data-act=undo]").click()
    expect(ui.locator("[data-field=account]").first).to_have_value("demo-a")
    ui.locator("[data-act=suffix]").click()
    ui.fill("#appendText", "#标签")
    ui.locator("[data-act=confirm]").click()
    assert ui.locator("textarea").first.input_value().endswith("#标签")
    for width, height in [(1440, 875), (890, 550), (390, 844)]:
        ui.set_viewport_size({"width": width, "height": height})
        assert ui.evaluate("document.documentElement.scrollWidth<=innerWidth")
    ui.locator("[data-act=review]").click()
    expect(ui.locator(".review")).to_have_count(3)
    ui.locator("[data-act=confirm]").click()
    expect(ui.locator(".record .sample")).to_have_count(3, timeout=12000)
    ui.locator("[data-act=captionInfo]").first.click()
    expect(ui.locator("dialog .caption")).to_contain_text("#标签")
    ui.keyboard.press("Escape")
    ui.fill("#search", "落日")
    expect(ui.locator(".record")).to_have_count(1)
    ui.locator("[data-act=exitDemo]").click()
    expect(ui.locator("#emptyDrop")).to_be_visible()
    assert not calls and not service.desk.jobs and not service.desk.accounts


def test_real_browser_import_review_no_network(service, ui):
    files = [str(SAMPLES / (n + ".mp4")) for n in ("sea", "fields", "sea")]
    ui.set_input_files("#files", files)
    expect(ui.locator("#modal-title")).to_contain_text("已加入 2 条，跳过 1 条")
    ui.keyboard.press("Escape")
    expect(ui.locator(".line")).to_have_count(2)
    assert not service.desk.accounts
    assert all(
        j["managed"] and j["width"] == 450 and j["height"] == 800
        for j in service.desk.jobs
    )
    ui.locator("[data-act=preview]").first.click()
    expect(ui.locator("dialog video")).to_have_js_property("videoWidth", 450)
    assert ui.locator("dialog video").evaluate("v=>v.duration") > 6
    ui.keyboard.press("Escape")
    ui.locator("[data-field=bulkVisibility]").select_option("only_you")
    expect(ui.locator("[data-field=visibility]").last).to_have_value("only_you")
    ui.locator("textarea").first.fill("你好 <script>\n#标签 🌊")
    expect(ui.locator("#doneTime")).to_have_text("已保存")
    ui.reload()
    expect(ui.locator("textarea").first).to_have_value("你好 <script>\n#标签 🌊")
    expect(ui.get_by_role("button", name="添加发布账号")).to_be_visible()
    assert not ui.locator("dialog[open]").count()
    assert not service.desk.busy
    ui.locator("[data-act=removeBatch]").click()
    ui.locator("[data-act=confirm]").click()
    expect(ui.locator("#emptyDrop")).to_be_visible()
    assert not list(service.desk.media.iterdir())
    assert all(Path(f).exists() for f in files)


@pytest.mark.skipif(
    __import__("sys").platform == "win32", reason="POSIX process signals"
)
def test_restart_when_launched_from_background(tmp_path):
    import signal
    import subprocess
    import sys

    # The first process is launched under a shell with Ctrl+C initially ignored.
    args = [
        sys.executable,
        "-B",
        str(ROOT.parent / "core/server.py"),
        "--no-open",
        "--home",
        str(tmp_path),
        "--port",
    ]
    port = 0
    for index, sig in enumerate((signal.SIGINT, signal.SIGTERM)):
        cmd = ["/bin/sh", "-c", 'trap "" INT; exec "$@"', "clipdeck", *args, str(port)]
        p = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        try:
            first = p.stdout.readline()
            assert "已启动" in first, first
            spec = json.loads((tmp_path / "active.json").read_text(encoding="utf-8"))
            if index == 1:
                assert port == spec["port"]
            port = spec["port"]
            c = HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("GET", "/health")
            assert json.loads(c.getresponse().read())["instance"] == spec["instance"]
            c.close()
            p.send_signal(sig)
            assert p.wait(timeout=7) == 0
            assert not (tmp_path / "active.json").exists()
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()


def test_assistant_is_per_batch_and_snippet_is_ephemeral(service, ui, monkeypatch):
    import time
    from contextlib import nullcontext

    d = service.desk
    a = {"id": uid(), "handle": "coast.example"}
    with d.lock:
        d.accounts.append(a)
        upload(d, "海边🌊" + "超长名字" * 16 + ".mp4")
        d.jobs[0].update(account=a["id"], visibility="only_you")
        d.state(save=True)
    ui.reload()
    calls = []
    excerpt = "Private example <img src=x> فقط للاختبار 🌊 " + "長" * 104
    monkeypatch.setattr(browser, "chrome", lambda _: nullcontext(object()))

    def post(ctx, j, step, check, commit):
        calls.append(step.auto_confirm)
        commit()
        step.assist(
            "请在 Chrome 中处理提示。",
            {
                "mode": "manual",
                "excerpt": excerpt,
                "until": int(time.time() + 900),
                "suggestion": "可能涉及个人信息",
            },
        )
        d.stop.wait(15)
        check()
        pytest.fail("expected user stop")

    monkeypatch.setattr(browser, "publish", post)
    ui.locator("[data-act=review]").click()
    expect(ui.locator("#autoConfirm")).to_be_checked()
    ui.locator("#autoConfirm").uncheck()
    expect(ui.locator("[data-act=confirm]")).to_be_enabled()
    ui.locator("[data-act=confirm]").evaluate("el=>{for(let i=0;i<10;i++) el.click()}")
    expect(ui.locator(".prompt-status")).to_contain_text("需要你处理")
    expect(ui.locator("#promptTime")).to_contain_text("还可等待")
    expect(ui.locator(".prompt-quote bdi")).to_have_text(excerpt)
    assert not ui.locator(".prompt-quote img").count()
    assert calls == [False]
    for width, height in [(1440, 835), (890, 550), (390, 844), (330, 680)]:
        ui.set_viewport_size({"width": width, "height": height})
        assert ui.evaluate("document.documentElement.scrollWidth<=innerWidth")
    ui.locator('button[data-act="focus"]').click()
    assert d.focus.wait(2)
    assert "Private example" not in d.db.read_text(encoding="utf-8")
    ui.locator("[data-act=stop]").click()
    expect(ui.locator("#progress")).to_be_hidden()
    assert d.jobs[0]["status"] == "uncertain"
    assert d.snapshot()["prompt"] is None
    assert d.jobs[0]["promptActions"][0]["mode"] == "manual"
    expect(ui.locator("details.prior summary")).to_have_text("查看弹窗处理记录")
    ui.locator("details.prior summary").click()
    expect(ui.locator("details.prior")).to_contain_text("在 Chrome 处理")
    assert "Private example" not in d.db.read_text(encoding="utf-8")
    assert calls == [False]


def test_reject_ambiguous_auto_confirm_flag(tmp_path):
    d = Desk(tmp_path, lambda _: None)
    id = upload(d)
    a = {"id": uid(), "handle": "creator"}
    d.accounts.append(a)
    d.jobs[0].update(account=a["id"], visibility="only_you")
    for value in ("false", 1, [], None):
        with pytest.raises(StudioError, match="弹窗处理方式"):
            d.dispatch(
                {
                    "op": "publish",
                    "ids": [id],
                    "review": [d.manifest(d.jobs[0])],
                    "autoConfirm": value,
                }
            )
    assert d.jobs[0]["status"] == "draft"
    assert not d.busy


def test_check_timeout_does_not_start_next_upload(tmp_path, monkeypatch):
    from contextlib import nullcontext

    from vendor.studio_form import PauseBatch

    d = Desk(tmp_path, lambda _: None)
    ids = [upload(d, "one.mp4"), upload(d, "two.mp4", "fields")]
    a = {"id": uid(), "handle": "creator"}
    d.accounts.append(a)
    for j in d.jobs:
        j.update(account=a["id"], visibility="only_you")
    calls = []
    monkeypatch.setattr(browser, "chrome", lambda _: nullcontext(object()))

    def blocked(ctx, j, step, check, commit):
        calls.append(j["id"])
        raise PauseBatch("检查尚未完成，未点击发布。")

    monkeypatch.setattr(browser, "publish", blocked)
    d.dispatch({"op": "publish", "ids": ids, "review": [d.manifest(j) for j in d.jobs]})
    d.worker.join(5)
    assert calls == ids[:1]
    assert [j["status"] for j in d.jobs] == ["failed", "draft"]
    assert "已暂停" in d.latest_notice
