"""Offline only. The Studio fixture is fulfilled by Playwright, never by TikTok."""

import json
import queue
import shutil
import threading
from contextlib import contextmanager
from pathlib import Path

import browser
import pytest
from playwright.sync_api import expect, sync_playwright
from queue_store import Desk, StudioError, uid
from server import WebServer
from vendor import studio_form as form


@pytest.fixture
def setup(tmp_path):
    events = queue.SimpleQueue()
    desk = Desk(tmp_path, lambda msg: events.put(json.loads(json.dumps(msg))))
    files = []
    for n in range(2):
        p = tmp_path / ("视频 & " + str(n) + ".mp4")
        asset = ("fields.mp4", "sea.mp4")[n]
        shutil.copyfile(Path(__file__).parents[1] / "web" / "assets" / asset, p)
        files.append(str(p))
    desk.import_files(files)
    assert len(desk.jobs) == 2
    desk.accounts = [
        {"id": uid(), "handle": n, "time": "2026-12-29"} for n in ["alpha", "beta"]
    ]
    ids = [j["id"] for j in desk.jobs]
    desk.dispatch(
        {
            "op": "edit",
            "ids": ids,
            "changes": {"roundRobin": True, "visibility": "only_you"},
        }
    )
    assert [j["account"] for j in desk.jobs] == [a["id"] for a in desk.accounts]
    return desk, events, files


def start(d):
    d.dispatch(
        {
            "op": "publish",
            "ids": [j["id"] for j in d.jobs],
            "review": [d.manifest(j) for j in d.jobs],
        }
    )
    d.worker.join(35)
    assert not d.worker.is_alive()


@contextmanager
def dummy(path):
    yield object()


def test_local_store(setup):
    d, _events, files = setup
    d.import_files(files)
    assert len(d.jobs) == 2
    e = Desk(d.home, lambda _: None)
    assert e.jobs == d.jobs
    if shutil.which("ffmpeg") and __import__("queue_store").tool("ffmpeg"):
        assert len(list(e.thumbs.glob("*.jpg"))) == 2
    d.dispatch({"op": "forget", "id": d.accounts[0]["id"]})
    assert not d.jobs[0]["account"]
    d.dispatch({"op": "remove", "ids": [d.jobs[0]["id"]]})
    assert Path(files[0]).exists()


def test_stale_manifest_blocked(setup):
    d, _, _ = setup
    review = [d.manifest(j) for j in d.jobs]
    d.jobs[0]["caption"] = "changed"
    with pytest.raises(StudioError):
        d.dispatch(
            {"op": "publish", "ids": [j["id"] for j in d.jobs], "review": review}
        )
    assert not d.busy


def test_require_visibility_and_account(setup):
    d, _, _ = setup
    d.jobs[0]["visibility"] = ""
    with pytest.raises(StudioError):
        start(d)
    d.jobs[0]["account"] = ""
    with pytest.raises(StudioError):
        start(d)


def test_duplicate_commit_and_recovery(setup, monkeypatch):
    d, _, files = setup
    monkeypatch.setattr(browser, "chrome", dummy)

    def uncertain(ctx, job, step, check, commit):
        commit()
        restored = Desk(d.home, lambda _: None)
        assert [j["status"] for j in restored.jobs] == ["uncertain", "draft"]
        raise TimeoutError()

    monkeypatch.setattr(browser, "publish", uncertain)
    start(d)
    assert [j["status"] for j in d.jobs] == ["uncertain", "draft"]
    d.import_files(files[:1])
    dup = d.jobs[-1]
    dup.update(account=d.accounts[0]["id"], visibility="everyone")
    with pytest.raises(StudioError, match="相同视频"):
        d.dispatch({"op": "publish", "ids": [dup["id"]], "review": [d.manifest(dup)]})
    d.dispatch({"op": "resolve", "ids": [d.jobs[0]["id"]], "posted": True})
    assert d.jobs[0]["status"] == "submitted"


def test_file_changed(setup, monkeypatch):
    d, _, files = setup
    Path(files[0]).write_bytes(b"changed")
    monkeypatch.setattr(browser, "chrome", dummy)

    def fake(ctx, j, step, check, commit):
        assert j["handle"] == "beta"
        commit()
        return "test"

    monkeypatch.setattr(browser, "publish", fake)
    start(d)
    assert [j["status"] for j in d.jobs] == ["failed", "submitted"]


def test_cancel(setup, monkeypatch):
    d, _, _ = setup
    monkeypatch.setattr(browser, "chrome", dummy)

    def cancel(ctx, j, step, check, commit):
        d.dispatch({"op": "stop"})
        commit()

    monkeypatch.setattr(browser, "publish", cancel)
    start(d)
    assert [j["status"] for j in d.jobs] == ["draft", "draft"]


# Chrome receives only this fixture via context.route. There is no live network path.
FORM = """<!doctype html><meta charset="utf-8"><body><input type="file" accept="video/*">
<div class="resolution-label-text">HD</div><div role="textbox" contenteditable="true">filename</div>
<div data-e2e="video_visibility_container"><button role="combobox" id="value"
 onclick="document.querySelectorAll('[role=option]').forEach(x=>x.hidden=false)">Everyone</button>
<div role="option" hidden>Friends</div><div role="option" hidden>Only you</div></div>
<button data-e2e="post_video_button" data-disabled="false">Post</button>
<div role="dialog" id="final-dialog" hidden>Post this video now?<button id="again"><div>Post now</div></button></div><div id="response"></div>
<script>
document.querySelectorAll('[role=option]').forEach(el=>el.onclick=()=>{
document.querySelector('#value').innerText=el.innerText;el.hidden=true});
document.querySelector('[data-e2e=post_video_button]').onclick=()=>document.querySelector('#final-dialog').hidden=false;
document.querySelector('#again').onclick=()=>{
document.querySelector('#final-dialog').hidden=true;
window.posted({caption:document.querySelector('[contenteditable]').innerText,scope:document.querySelector('#value').innerText,
filename:document.querySelector('input').files[0].name});
document.querySelector('#response').innerText="Video published"};
</script></body>"""


def simulate(monkeypatch, d, sink, wrong=False):
    @contextmanager
    def isolated(profile):
        account = d.account(profile.name)["handle"]
        if wrong:
            account = "wrongname"
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                str(profile), channel="chrome", headless=True, service_workers="block"
            )
            ctx.expose_function(
                "posted", lambda content: sink.append((account, content))
            )

            def fixture(route):
                url = route.request.url
                if url == browser.UPLOAD:
                    body = FORM
                elif url.startswith(browser.BASE + "/@"):
                    body = f'<a data-e2e="nav-profile" href="/@{account}">Profile</a>'
                else:
                    return route.abort()
                route.fulfill(
                    status=200, content_type="text/html;charset=utf-8", body=body
                )

            ctx.route("**/*", fixture)
            try:
                yield ctx
            finally:
                ctx.close()

    monkeypatch.setattr(browser, "chrome", isolated)


def test_wrong_account_never_clicks(setup, monkeypatch):
    d, _, _ = setup
    sink = []
    simulate(monkeypatch, d, sink, True)
    start(d)
    assert not sink
    assert "wrongname" in d.jobs[0]["note"]
    assert d.jobs[0]["status"] == "failed"
    assert d.jobs[1]["status"] == "draft"
    assert "wrongname" in d.accounts[0]["issue"]


def test_two_owners_two_videos(setup, monkeypatch):
    d, _, files = setup
    sink = []
    simulate(monkeypatch, d, sink)
    d.jobs[0].update(caption="中文 #snow 👋")
    d.jobs[1].update(caption="My trip", visibility="friends")
    start(d)
    assert all(j["status"] == "submitted" for j in d.jobs), d.jobs
    assert sink == [
        (
            "alpha",
            {
                "filename": Path(files[0]).name,
                "scope": "Only you",
                "caption": "中文 #snow 👋",
            },
        ),
        (
            "beta",
            {"filename": Path(files[1]).name, "scope": "Friends", "caption": "My trip"},
        ),
    ]


def test_browser_uncertain(monkeypatch):
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body=FORM.replace("Video published", "Processing"),
            ),
        )
        page.goto(browser.UPLOAD)
        page.expose_function("posted", lambda d: None)
        count = []
        with pytest.raises(StudioError, match="回执"):
            form._post_video(
                page,
                page.main_frame,
                {"visibility": "everyone", "caption": "filename"},
                lambda: None,
                lambda: count.append("click"),
                seconds=1.4,
            )
        assert len(count) == 1
        b.close()


@contextmanager
def working_ui(desk):
    server = WebServer(desk.home, 0)
    server.desk = desk
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    errors = []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome", headless=True)
            page = b.new_page(
                viewport={"width": 890, "height": 560}, service_workers="block"
            )
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route(
                "**/*",
                lambda r: (
                    r.continue_()
                    if r.request.url.startswith(server.origin + "/")
                    else r.abort()
                ),
            )
            page.goto(server.origin + "/")
            page.locator("#tabs button").first.wait_for()
            yield page
            b.close()
            assert not errors
    finally:
        server.shutdown()
        server.server_close()
        worker.join(5)


def test_ui(setup, monkeypatch):
    d, _, _ = setup
    d.dispatch(
        {
            "op": "edit",
            "ids": [j["id"] for j in d.jobs],
            "changes": {"account": "", "visibility": ""},
        }
    )
    sink = []
    simulate(monkeypatch, d, sink)
    with working_ui(d) as page:
        assert page.locator(".line").count() == 2
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
        page.locator("[data-act=round]").click()
        page.locator("[data-act=confirm]").click()
        expect(page.locator("[data-field=account]").last).to_have_value(
            d.accounts[1]["id"]
        )
        page.locator("[data-field=bulkVisibility]").select_option("only_you")
        expect(page.locator("[data-field=visibility]").first).to_have_value("only_you")
        page.locator("textarea").first.fill("海边 #trip")
        page.locator("[data-act=review]").click()
        expect(page.locator(".review")).to_have_count(2)
        assert "海边 #trip" in page.locator("dialog").inner_text()
        page.locator("[data-act=confirm]").click()
        expect(page.locator(".record .submitted")).to_have_count(2, timeout=50000)
        assert len(sink) == 2 and sink[0][1]["caption"] == "海边 #trip", d.jobs
        assert sink[0][0] == "alpha" and sink[1][0] == "beta"


def test_no_unrelated_profile_is_allowed():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body='<a href="/@other">Post from other account</a>',
            ),
        )
        page.goto(browser.BASE + "/@other")
        assert browser.owner(page) == ""
        page.evaluate(
            """document.body.innerHTML+='<button data-e2e="edit-profile">Edit profile</button>'"""
        )
        assert browser.owner(page) == "other"
        page.evaluate(
            """document.body.innerHTML+='<a data-e2e="nav-profile" href="/@one">Profile</a>'"""
        )
        with pytest.raises(StudioError):
            browser.owner(page)
        b.close()


def test_final_guard_blocks_wrong_video(tmp_path):
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content(FORM)
        f = tmp_path / "wrong.mp4"
        f.write_bytes(b"wrong")
        page.locator("input").set_input_files(f)
        with pytest.raises(StudioError, match="视频不一致"):
            form._post_video(
                page,
                page.main_frame,
                {
                    "name": "original.mp4",
                    "caption": "filename",
                    "visibility": "everyone",
                },
                lambda: None,
                lambda: pytest.fail("submitted"),
            )
        b.close()


TOUR = """
<div id="react-joyride-portal" style="position:fixed;inset:0;z-index:10">
 <div role="presentation" data-test-id="overlay" class="react-joyride__overlay"
 style="position:fixed;inset:0;background:rgba(0,0,0,.25)"></div>
</div>
<div id="react-joyride-step-0" style="position:fixed;right:20px;top:20px;z-index:11">
 <div class="__floater __floater__open"><div class="__floater__body">
 <div class="react-joyride__tooltip" role="alertdialog">
  <h2>New editing features added</h2>
  <button role="button" onclick="window.dismissed=true;document.getElementById('react-joyride-portal').remove();document.getElementById('react-joyride-step-0').remove()"><div>Got it</div></button>
  <button role="button" aria-label="Last" hidden>Last</button>
 </div>
 </div></div>
</div>"""


def test_upload_with_studio_tour(setup, monkeypatch):
    d, _, files = setup
    sink = []
    # Insert after the upload control changes, exactly when the editor appears.
    import sys

    html = FORM.replace(
        "</body>",
        """<script>document.querySelector('input').onchange=()=>document.body.insertAdjacentHTML('beforeend',"""
        + json.dumps(TOUR)
        + """)</script></body>""",
    )
    monkeypatch.setattr(sys.modules[__name__], "FORM", html)
    simulate(monkeypatch, d, sink)
    d.jobs = d.jobs[:1]
    d.jobs[0].update(visibility="everyone")
    start(d)
    assert d.jobs[0]["status"] == "submitted", d.jobs
    assert len(sink) == 1 and sink[0][1]["filename"] == Path(files[0]).name
    assert [event["mode"] for event in d.jobs[0]["promptActions"]] == ["tour", "auto"]
    assert all(set(event) == {"mode", "time"} for event in d.jobs[0]["promptActions"])


def test_tour_handler_does_not_accept_other_prompts():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body=FORM
                + TOUR.replace("New editing features added", "Copyright check"),
            ),
        )
        page.goto(browser.UPLOAD)
        from playwright.sync_api import TimeoutError as PlaywrightTimeout

        with form.editor_tour_handler(page), pytest.raises(PlaywrightTimeout):
            form._editor(page).click(trial=True, timeout=900)
        assert page.locator("[role=alertdialog]").is_visible()
        assert not page.evaluate("!!window.dismissed")
        b.close()


def test_helpful_browser_timeout_does_not_leak_page_text():
    from playwright.sync_api import TimeoutError as PlaywrightTimeout
    from queue_store import failure_reason

    error = PlaywrightTimeout(
        "react-joyride__overlay intercepts pointer events; example-private-text"
    )
    reason = failure_reason(error, "填写视频文案")
    assert "填写视频文案" in reason and "引导" in reason and "private" not in reason


def test_live_style_preflight_dismisses_split_tour_but_never_posts():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html;charset=utf-8", body=FORM + TOUR
            ),
        )
        page.goto(browser.UPLOAD)
        assert (
            page.locator("#react-joyride-portal .react-joyride__tooltip").count() == 0
        )
        assert page.locator(".react-joyride__overlay:visible").count() == 1
        page.evaluate(
            """document.addEventListener("click",e=>{if(e.target.closest("button[data-e2e=post_video_button]")) window.postAttempt=true},true)"""
        )
        with form.editor_tour_handler(page):
            form._set_description(page, page.main_frame, "filename", lambda: None)
            btn = form._prepare_post(
                page,
                page.main_frame,
                {"caption": "filename", "visibility": "everyone"},
                lambda: None,
            )
        assert btn.is_enabled()
        assert page.evaluate("window.dismissed && !window.postAttempt")
        assert not page.locator(".react-joyride__overlay").count()
        b.close()


def test_studio_needs_reupload():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content(
            FORM
            + '<div class="jsx-2094875959 upload-text-container"><span>Something went wrong</span><span>Re-upload this file: sample.mp4</span></div>'
        )
        with pytest.raises(StudioError, match="重新上传"):
            form._ready(page.main_frame)
        b.close()


def test_owner_retries_navigation_only(monkeypatch):
    from unittest.mock import Mock

    ctx = Mock()
    page = ctx.new_page.return_value
    page.is_closed.return_value = False
    visit = Mock(side_effect=[browser.PageLoadError("loading"), None])
    monkeypatch.setattr(browser, "visit", visit)
    monkeypatch.setattr(browser, "owner", lambda tab: "example")
    browser.confirm_owner(ctx, "example", lambda: None)
    assert visit.call_count == 2
    page.close.assert_called_once()
    visit = Mock()
    monkeypatch.setattr(browser, "visit", visit)
    with pytest.raises(StudioError, match="已拦截"):
        browser.confirm_owner(ctx, "another", lambda: None)
    assert visit.call_count == 1


def test_wait_keeps_unknown_dialog_for_user():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.set_content(
            FORM + TOUR.replace("New editing features added", "Other warning")
        )
        events = []

        def simulate_user(msg):
            events.append(msg)
            if "Chrome" in msg:
                page.get_by_role("button", name="Got it").click()

        with form.editor_tour_handler(page):
            form._ensure_clickable(
                page, form._editor(page), lambda: None, simulate_user, wait_seconds=10
            )
        assert "请在 Chrome" in events[0]
        assert page.evaluate("window.dismissed")
        b.close()


def test_manual_review_keeps_last_error_and_checkpoint(setup, monkeypatch):
    d, _, _ = setup
    monkeypatch.setattr(browser, "chrome", dummy)

    def late_error(ctx, job, step, check, commit):
        commit()
        step("已点击发布，正在等待 TikTok 回执")
        raise StudioError("TikTok 提示网络连接异常，未收到明确的提交回执。")

    monkeypatch.setattr(browser, "publish", late_error)
    start(d)
    j = d.jobs[0]
    assert j["status"] == "uncertain"
    assert "网络连接异常" in j["note"]
    d.dispatch({"op": "resolve", "ids": [j["id"]], "posted": False})
    d.dispatch({"op": "edit", "ids": [j["id"]], "changes": {"caption": "new text"}})
    j = Desk(d.home, lambda _: None).jobs[0]
    assert j["status"] == "draft"
    assert [e["status"] for e in j["history"]] == ["committed", "uncertain", "draft"]
    assert "网络连接异常" in j["history"][1]["note"]
    assert j["history"][1]["handle"] == "alpha"
    assert all(
        "path" not in e and "caption" not in e and "hash" not in e for e in j["history"]
    )


@pytest.fixture
def studio_page():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        page = b.new_page()
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html;charset=utf-8", body=FORM
            ),
        )
        page.goto(browser.UPLOAD)
        yield page
        b.close()


def test_redirect_to_empty_studio_is_not_acceptance(studio_page):
    page = studio_page
    page.evaluate(
        """() => {history.pushState({}, "", "/tiktokstudio/content");document.body.innerHTML='<div>Posts 0</div><div>No posts yet</div>'}"""
    )
    with pytest.raises(StudioError, match="内容管理"):
        form._wait_for_receipt(page, page.main_frame, {"caption": "sample"}, 0.75, None)


def test_transient_toast_is_classified_but_not_logged(studio_page):
    page = studio_page
    page.evaluate("""() => {
        const toast=document.createElement('div');
        toast.setAttribute('role','alert');
        toast.innerText="Network error. secret-personal-example";document.body.append(toast);
        setTimeout(()=>toast.remove(),380);
    }""")
    events = []
    with pytest.raises(StudioError, match="网络连接异常") as exc:
        form._wait_for_receipt(
            page, page.main_frame, {"caption": "sample"}, 1.2, events.append
        )
    assert not page.locator("[role=alert]").count()
    assert "secret-personal" not in (str(exc.value) + repr(events))


def test_rights_dialog_does_not_auto_confirm(studio_page):
    page = studio_page
    page.evaluate("""() => {
        document.body.innerHTML='<div role="dialog">Music copyright warning <button onclick="window.clicked=true">Post now</button></div>'
    }""")
    events = []
    with pytest.raises(StudioError, match="版权"):
        form._wait_for_receipt(
            page, page.main_frame, {"caption": "sample"}, 0.8, events.append
        )
    assert not page.evaluate("!!window.clicked")
    assert "Chrome" in events[0]


def test_caption_and_preview_cannot_forge_receipt(studio_page):
    page = studio_page
    page.evaluate(
        """() => {document.body.innerHTML='<div contenteditable="true">Video published</div><div>Video published</div>'}"""
    )
    assert not form._has_receipt(page, {"caption": "Video published"})
    page.evaluate(
        """() => {document.body.innerHTML='<div role="row">Video published</div><div role="status" hidden>Post published</div>'}"""
    )
    assert not form._has_receipt(page, {"caption": "normal text"})


def test_unrelated_redirect_never_confirms_or_clicks(studio_page):
    page = studio_page
    page.goto("https://example.org/tiktokstudio/upload")
    page.evaluate(
        """() => {document.body.innerHTML='<div>Video published</div><button onclick="window.clicked=true">Post now</button>'}"""
    )
    with pytest.raises(StudioError, match="页面已变化"):
        form._wait_for_receipt(page, page.main_frame, {"caption": "sample"}, 0.8, None)
    assert not page.evaluate("!!window.clicked")


FIRST_POST = """<div class="TUXModal common-modal common-modal-width--medium">
    <h3>Ready to post?</h3>
    <p>Information about faces and voices. To agree, tap continue.</p>
    <a>Learn more</a>
    <div class="common-modal-footer">
        <button onclick="window.back = true">Go back</button>
        <button onclick="window.agreed = true; document.body.innerHTML = '&lt;div role=status&gt;Video posted&lt;/div&gt;'">Continue</button>
    </div></div>"""


def test_first_post_consent_is_left_to_account_holder(studio_page):
    page = studio_page
    page.set_content(FIRST_POST)
    events = []
    with pytest.raises(StudioError, match="人脸和声音"):
        form._wait_for_receipt(
            page, page.main_frame, {"caption": "sample"}, 0.8, events.append
        )
    assert len(events) == 1 and "Continue" in events[0] and "Go back" in events[0]
    assert not page.evaluate("!!window.agreed || !!window.back")
    assert page.get_by_text("Ready to post?").is_visible()


def test_web_receipt_after_human_consent(studio_page):
    page = studio_page
    page.set_content(FIRST_POST)

    def human(msg):
        assert "Continue" in msg and not page.evaluate("!!window.agreed")
        page.get_by_role("button", name="Continue").click()

    answer = form._wait_for_receipt(
        page, page.main_frame, {"caption": "sample"}, 3, human
    )
    assert "确认提交" in answer
    assert page.evaluate("!!window.agreed")


def test_no_schedule_and_no_early_submit(studio_page):
    page = studio_page
    page.set_content(
        FORM
        + '<div class="upload-text-container">Uploading 72%</div><input type=radio value=schedule checked>'
    )
    assert form._ready(page.main_frame) is None
    page.locator(".upload-text-container").evaluate("e=>e.innerText='Uploaded'")
    with pytest.raises(StudioError, match="定时发布"):
        form._post_video(
            page,
            page.main_frame,
            {"caption": "filename", "visibility": "everyone"},
            lambda: None,
            lambda: pytest.fail("submitted"),
        )


def test_never_confirm_unsupported_warning(studio_page):
    page = studio_page
    page.set_content(
        '<div class="TUXModal">Disable privacy settings? <button onclick="window.confirmed=(window.confirmed||0)+1">Post now</button></div>'
    )
    assert form._plain_post_now(page) is None
    with pytest.raises(StudioError, match="可见范围或隐私"):
        form._wait_for_receipt(
            page,
            page.main_frame,
            {"caption": "sample", "visibility": "only_you"},
            0.6,
            None,
            lambda: None,
        )
    assert page.evaluate("window.confirmed||0") == 0


def test_content_title_is_not_receipt_but_success_toast_is(studio_page):
    page = studio_page
    page.evaluate(
        """() => {history.pushState({}, "", "/tiktokstudio/content");document.body.innerHTML='<div>Video published</div>'}"""
    )
    assert not form._has_receipt(page, {"caption": "other"})
    page.evaluate(
        """() => {document.body.innerHTML='<div class="TUXToast"><div>Video published</div></div>'}"""
    )
    assert form._has_receipt(page, {"caption": "other"})


def test_reopen_after_publication_shows_result_and_previous_steps(setup):
    d, _, _ = setup
    for j in d.jobs:
        j.update(
            status="submitted",
            time="12:00",
            note="Studio 已确认",
            handle="alpha",
            history=[
                {
                    "time": "11:59",
                    "status": "committed",
                    "handle": "alpha",
                    "note": "等待授权 <b>unauthorized html</b>",
                }
            ],
        )
    d.persist()
    with working_ui(d) as page:
        assert page.locator(".record .submitted").first.is_visible()
        page.locator(".record summary").first.click()
        assert page.get_by_text("等待授权", exact=False).first.is_visible()
        assert not page.locator("details b").count()
        assert page.locator("details").first.evaluate(
            "el=>el.clientWidth<=el.parentNode.clientWidth"
        )


def test_ambiguous_audience_never_accepted(studio_page):
    el = studio_page.locator("#value")
    el.evaluate("el=>el.innerText='Everyone\\nOnly you'")
    assert not form._matches(el, "only_you")
    assert not form._matches(el, "everyone")


def test_wrong_size_blocks_even_for_matching_name(studio_page, tmp_path):
    f = tmp_path / "same.mp4"
    f.write_bytes(b"not the selected file")
    studio_page.locator("input[type=file]").set_input_files(f)
    with pytest.raises(StudioError, match="视频大小"):
        form._prepare_post(
            studio_page,
            studio_page.main_frame,
            {
                "name": f.name,
                "size": 1,
                "caption": "filename",
                "visibility": "everyone",
            },
            lambda: None,
        )


def test_more_public_than_expected_stops_batch(setup, monkeypatch):
    d, _, _ = setup
    seen = []

    def publish(ctx, j, step, check, commit):
        commit()
        seen.append(j["id"])
        return {"postId": "7" * 19, "postStatus": "everyone"}

    monkeypatch.setattr(browser, "chrome", dummy)
    monkeypatch.setattr(browser, "publish", publish)
    start(d)
    assert seen == [d.jobs[0]["id"]]
    assert [j["status"] for j in d.jobs] == ["submitted", "draft"]
    assert "请立即检查" in d.jobs[0]["note"]
