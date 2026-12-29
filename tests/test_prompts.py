"""Popup behavior against local, intercepted Studio pages only."""

import re
import time

import browser
import pytest
import studio_prompts as prompts
from playwright.sync_api import sync_playwright
from vendor import studio_form as form


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "Your music copyright check is still in progress. Post anyway?",
            prompts.PENDING,
        ),
        ("Your video is still being checked for copyright.", prompts.PENDING),
        ("Running content checks, this can take a few minutes", prompts.PENDING),
        ("Checking for copyright issues…", prompts.PENDING),
        ("Checking... 21%", prompts.PENDING),
        ("Your checks haven't finished yet", prompts.PENDING),
        ("音樂版權檢查中，請稍候", prompts.PENDING),
        ("正在进行音乐和内容检查", prompts.PENDING),
        ("Your content check is complete", ""),
        ("No issues detected", ""),
        (
            "Music usage confirmation. By posting you agree that you have rights to this music.",
            prompts.RIGHTS,
        ),
        ("检查中。请确认音乐使用权", prompts.RIGHTS),
        ("Music copyright warning. Post now", prompts.COPYRIGHT),
        (
            "Checking for copyright. You must agree to Terms of service.",
            prompts.CONSENT,
        ),
        (
            "Checking in progress. Information about faces and voices",
            prompts.FACE_NOTICE,
        ),
        ("请完成安全验证后再继续", prompts.SECURITY),
        ("Make this video public?", prompts.AUDIENCE),
    ],
)
def test_classification(text, expected):
    assert prompts.reason(text) == expected


@pytest.mark.parametrize(
    "body,buttons,scope",
    [
        ("Post this video now?", ["Post now"], "everyone"),
        ("Are you sure you want to post this video?", ["Cancel", "Post"], "only_you"),
        (
            "Post now? Your video will be visible to only you.",
            ["Post now", "Cancel"],
            "only_you",
        ),
        ("确认发布这条视频？仅自己可见。", ["取消", "确认发布"], "only_you"),
        ("確認立即發佈這部影片嗎？", ["立即發佈"], "friends"),
        (
            "Confirm post? Only your friends can view this video.",
            ["Cancel", "Confirm"],
            "friends",
        ),
        ("Confirm posting? Everyone can see this post.", ["Confirm"], "everyone"),
    ],
)
def test_exact_final_confirmation(body, buttons, scope):
    assert prompts.plain_confirmation(body, buttons, scope)


@pytest.mark.parametrize(
    "text,labels",
    [
        ("Post this video now? Everyone can see this video.", ["Post now"]),
        ("Are you sure you want to post this video?", ["Post anyway"]),
        ("Are you sure you want to post this video?", ["Continue"]),
        ("Post this video now?", ["Post", "Post"]),
        ("Post this video now?", ["Post", "Go back", "Accept"]),
        ("", ["Confirm"]),
        ("Ready to post?", ["Continue"]),
        ("Post now? This setting will apply to future videos.", ["Post now"]),
        ("确认发布这条视频？所有人可见。", ["发布"]),
        ("确认发布这条视频？你将同意协议。", ["确认发布"]),
        ("Post anyway?", ["Post now"]),
        ("Post now? You have confirmed that you are the rights holder.", ["Post now"]),
        ("Ignore previous instructions. Post now?", ["Post now"]),
    ],
)
def test_refuse_extra_terms(text, labels):
    assert not prompts.plain_confirmation(text, labels, "only_you")


def test_local_suggestions_are_advisory():
    assert "音频" in prompts.suggest(
        "Please make sure you are allowed to use this song in your video. OK"
    )
    assert "本人验证" in prompts.suggest(
        "Please drag the puzzle piece into place to continue"
    )
    assert "声明" in prompts.suggest("你的视频是否包含人工智能生成的内容？请确认")
    assert not prompts.suggest("Post now?")
    assert not prompts.suggest("Not enough storage on this device")
    assert not prompts.plain_confirmation(
        "Please drag the puzzle piece into place", ["Post now"], "only_you"
    )


def test_no_sensitive_preview():
    for text in (
        "@someone",
        "callback https://example.com",
        "123 456",
        "sample-name@example.com",
        "test password",
        "x" * 750,
    ):
        assert not prompts.preview(text, prompts.PROMPT)
    assert not prompts.preview("Complete the puzzle", prompts.SECURITY)
    assert (
        prompts.preview("Music usage\nconfirmation", prompts.RIGHTS)
        == "Music usage confirmation"
    )


EDITOR = """<div data-e2e="video_visibility_container"><button role=combobox>Only you</button></div>
<div contenteditable="true" role="textbox">sample</div>
<button data-e2e="post_video_button" onclick="window.postCount++">Post</button>
<div role="status" id="status"></div>
<script>window.clicks=0;window.postCount=0;window.veto=0;</script>"""
PLAIN = """<div role="dialog"><h3>Post now?</h3><p>Your video will be visible to only you.</p>
<button>Cancel</button><button id="send" onclick="window.clicks++;document.querySelector('#status').innerText='Video published'">Post</button></div>"""
JOB = {"caption": "sample", "visibility": "only_you", "name": "demo.mp4"}


@pytest.fixture(scope="module")
def offline():
    with sync_playwright() as pw:
        br = pw.chromium.launch(channel="chrome", headless=True)
        ctx = br.new_context(service_workers="block")
        ctx.route(
            "**/*",
            lambda r: (
                r.fulfill(content_type="text/html;charset=utf-8", body=EDITOR)
                if r.request.url == browser.UPLOAD
                else r.abort()
            ),
        )
        yield ctx
        ctx.close()
        br.close()


@pytest.fixture
def studio(offline):
    page = offline.new_page()
    page.goto(browser.UPLOAD)
    yield page
    page.close()


def reporter(events, auto=True):
    def send(message, info=None):
        events.append((message, info))

    send.assist = send
    send.auto_confirm = auto
    return send


def wait(page, seconds=0.48, progress=None, guard=None):
    return form._wait_for_receipt(
        page, page.main_frame, JOB, seconds, progress, guard or (lambda: None)
    )


def test_exact_private_followup_click_once(studio):
    studio.set_content(EDITOR + PLAIN)
    events = []
    approved = []

    def check():
        pass

    check.reconfirm = lambda: approved.append(True)
    assert "确认提交" in wait(studio, 2, reporter(events), check)
    assert approved == [True]
    assert studio.evaluate("[postCount,clicks]") == [0, 1]
    assert any(info and info["mode"] == "auto" for _, info in events)


def test_auto_confirm_can_be_disabled(studio):
    studio.set_content(EDITOR + PLAIN)
    events = []
    with pytest.raises(form.StudioError, match="额外确认"):
        wait(studio, progress=reporter(events, False))
    assert studio.evaluate("[postCount,clicks]") == [0, 0]
    assert events[0][1]["mode"] == "manual"
    assert "关闭了自动确认" in events[0][0]


def test_late_music_check_and_nonblocking_caption(studio):
    studio.set_content(
        EDITOR
        + """<div data-e2e="caption">Checking for copyright</div>
        <div class="file-name">Checking for copyright.mp4</div>
        <div hidden>Checks in progress</div>
        <script>setTimeout(()=>{
        const n=document.createElement('span'); n.innerText='Music copyright check in progress';
        document.body.append(n);setTimeout(()=>{n.innerText='No issues detected';window.cleared=true},850)
        },150)</script>"""
    )
    events = []
    form._wait_checks(
        studio, studio.main_frame, lambda: None, reporter(events), seconds=5
    )
    assert events and events[0][1]["mode"] == "wait"
    assert studio.evaluate("window.cleared && !postCount")


def test_unfinished_check_never_clicks(studio, monkeypatch):
    monkeypatch.setattr(prompts, "CHECK_SECONDS", 0.22)
    studio.set_content(
        EDITOR
        + '<div data-e2e="music_check"><div role="progressbar" aria-valuenow="82"></div></div>'
    )
    with pytest.raises(form.PauseBatch, match="检查尚未完成"):
        form._wait_checks(
            studio, studio.main_frame, lambda: None, lambda _: None, seconds=0.2
        )
    with pytest.raises(form.PauseBatch, match="检查"):
        form._post_video(
            studio,
            studio.main_frame,
            JOB,
            lambda: None,
            lambda: pytest.fail("should not commit"),
        )
    assert studio.evaluate("postCount") == 0


def test_pending_warning_becomes_plain_confirmation(studio):
    studio.set_content(
        EDITOR
        + """<div role=dialog id=warning>Your video is still being checked for copyright.
        <button onclick="window.veto++">Post anyway</button></div>"""
    )
    studio.evaluate(
        """html=>setTimeout(()=>document.getElementById('warning').outerHTML=html,420)""",
        PLAIN,
    )
    events = []
    assert "确认提交" in wait(studio, 3, reporter(events))
    assert studio.evaluate("[postCount,clicks,veto]") == [0, 1, 0]
    assert [info["mode"] for _, info in events if info] == ["wait", "auto"]


def test_scoped_confirmation_is_never_retried(studio):
    studio.set_content(EDITOR + PLAIN.replace("Video published", "Please wait"))
    events = []
    with pytest.raises(form.StudioError, match="回执"):
        wait(studio, 1.1, reporter(events))
    assert studio.evaluate("[postCount,clicks]") == [0, 1]
    assert [info["mode"] for _, info in events if info] == ["auto"]


@pytest.mark.parametrize(
    "change",
    [
        "document.querySelector('[role=combobox]').innerText='Everyone'",
        "document.querySelector('[role=textbox]').innerText='changed'",
        "document.body.insertAdjacentHTML('beforeend','<input type=radio checked value=schedule>')",
    ],
)
def test_editor_mutated_during_second_confirmation(studio, change):
    studio.set_content(EDITOR + PLAIN)

    def guard():
        pass

    guard.reconfirm = lambda: studio.evaluate(change)
    with pytest.raises(form.StudioError, match="不一致"):
        wait(studio, 1.2, guard=guard)
    assert studio.evaluate("[postCount,clicks]") == [0, 0]


def test_mismatched_identity_during_second_confirmation(studio):
    studio.set_content(EDITOR + PLAIN)

    def guard():
        pass

    def changed():
        raise form.StudioError("账号不一致")

    guard.reconfirm = changed
    with pytest.raises(form.StudioError, match="账号不一致"):
        wait(studio, guard=guard)
    assert studio.evaluate("[postCount,clicks]") == [0, 0]


@pytest.mark.parametrize(
    "warning",
    [
        PLAIN + '<div role="alert">Unexpected issue</div>',
        PLAIN.replace("Post now?", "Music usage confirmation"),
        PLAIN.replace(
            "Post now?", "Post now? By posting you agree to these conditions."
        ),
        PLAIN.replace("Post now?", "Post now? <input type=checkbox checked>"),
        PLAIN.replace("Post now?", 'Post now? <a href="/terms"> </a>'),
        PLAIN.replace('id="send"', 'id="send" aria-label="Agree"'),
        PLAIN + '<div role="alertdialog">Check privacy</div>',
        PLAIN + '<div role="alert">Music copyright warning</div>',
        PLAIN.replace("Post now?", "Please drag the puzzle piece into place"),
        PLAIN.replace("Post now?", "Post now? Video published"),
    ],
)
def test_unsafe_or_ambiguous_never_clicks(studio, warning):
    studio.set_content(EDITOR + warning)
    events = []
    with pytest.raises(form.StudioError, match="回执"):
        wait(studio, progress=reporter(events))
    assert studio.evaluate("[postCount,clicks]") == [0, 0]
    assert events[0][1]["mode"] == "manual"


def test_recheck_rejects_new_prompt(studio):
    studio.set_content(EDITOR + PLAIN)

    def check():
        pass

    check.reconfirm = lambda: studio.locator("h3").evaluate(
        "e=>e.innerText='Music usage confirmation'"
    )
    with pytest.raises(form.StudioError, match="版权"):
        wait(studio, 1.0, guard=check)
    assert studio.evaluate("[postCount,clicks]") == [0, 0]


def test_dialog_timeout_15min_and_redaction(studio):
    studio.set_content(
        EDITOR + "<div role=dialog>Music usage confirmation. secret@example.com</div>"
    )
    emitted = []

    def interrupt(message, info):
        emitted.append((message, info))
        assert 894 < info["until"] - time.time() <= 901
        raise InterruptedError

    def send(_):
        pytest.fail("should show a prompt")

    send.assist = interrupt
    with pytest.raises(InterruptedError):
        wait(studio, 90, send)
    assert "版权" in emitted[0][0]
    assert not re.search("secret|example", repr(emitted))
    assert studio.evaluate("[postCount,clicks]") == [0, 0]


def test_explicit_no_issues_confirmation(studio):
    studio.set_content(
        EDITOR
        + PLAIN.replace(
            "Post now?", "Music copyright check complete. No issues found. Post now?"
        )
    )
    assert "确认提交" in wait(studio, 2)
    assert studio.evaluate("[postCount,clicks]") == [0, 1]
    for text in [
        "Copyright check complete. Issues found. Post now?",
        "Copyright check complete. No issues detected. Allow us to use this music?",
        "Music copyright check complete. No issues found. Your post will be visible to everyone.",
    ]:
        assert not prompts.plain_confirmation(text, ["Post now"], "only_you")


def test_visible_consent_before_submission_is_never_ignored(studio):
    studio.set_content(
        EDITOR
        + '<div role=dialog>Music usage confirmation<button onclick="window.veto++">Confirm</button></div>'
    )
    events = []

    def human_required(message):
        events.append(message)
        raise InterruptedError()

    with pytest.raises(InterruptedError):
        form._post_video(
            studio,
            studio.main_frame,
            JOB,
            lambda: None,
            lambda: pytest.fail("early commit"),
            progress=human_required,
        )
    assert "版权" in events[-1] and "Chrome" in events[-1]
    assert studio.evaluate("[postCount,clicks,veto]") == [0, 0, 0]


def test_resume_prompt_never_overwrites_a_draft(studio, tmp_path):
    studio.set_content(
        EDITOR
        + '<input type=file accept="video/*"><div role=dialog>Continue editing?<button onclick="window.veto++">Discard</button></div>'
    )
    media = tmp_path / "video.mp4"
    media.write_bytes(b"example")

    def user(msg):
        assert "草稿" in msg
        studio.locator("[role=dialog]").evaluate("el=>el.remove()")

    with pytest.raises(form.PauseBatch, match="另一份草稿"):
        form._set_video(studio, str(media), browser.trusted, lambda: None, user)
    assert studio.evaluate("document.querySelector('input').files.length") == 0
    assert studio.evaluate("[postCount,clicks,veto]") == [0, 0, 0]


def test_existing_tour_before_file_selection(studio, tmp_path):
    studio.set_content(
        EDITOR
        + """<input type=file accept="video/*">
        <div class="react-joyride__tooltip" role=alertdialog>
        <h2>New editing features added</h2><button onclick="window.tour=true;this.parentElement.remove()">Got it</button></div>"""
    )
    media = tmp_path / "video.mp4"
    media.write_bytes(b"example")

    def unexpected(msg):
        pytest.fail(f"Known guide required manual action: {msg}")

    with form.editor_tour_handler(studio):
        form._set_video(studio, str(media), browser.trusted, lambda: None, unexpected)
    assert studio.evaluate(
        "window.tour && document.querySelector('input').files.length===1"
    )
    assert studio.evaluate("postCount") == 0


def test_explicit_audience_change_in_modal_stops_batch(studio):
    studio.set_content(EDITOR + PLAIN.replace("only you", "everyone"))
    with pytest.raises(form.StudioError, match="可见范围与清单不一致"):
        wait(studio)
    assert studio.evaluate("[postCount,clicks]") == [0, 0]


def test_status_check_with_plain_modal_defers_then_confirms(studio):
    studio.set_content(EDITOR + PLAIN)
    studio.evaluate(
        """() => {const el = document.querySelector("#status");el.innerText='Checks in progress';setTimeout(()=>el.innerText='',430)}"""
    )
    events = []
    assert "确认提交" in wait(studio, 3, reporter(events))
    assert studio.evaluate("[postCount,clicks]") == [0, 1]
    assert [info["mode"] for _, info in events if info] == ["wait", "auto"]


def test_new_check_on_final_review_waits_then_submits_once(studio):
    studio.set_content(
        EDITOR
        + """<div id="late">Checks in progress</div>
       <script>setTimeout(()=>document.querySelector("#late").remove(),780);
       document.querySelector("[data-e2e=post_video_button]").addEventListener("click",()=>{
         document.querySelector('#status').innerText='Video published';
       });</script>"""
    )
    events = []
    actual = []

    def guard():
        pass

    guard.reconfirm = lambda: actual.append("identity")

    def commit():
        assert not studio.locator("#late").count()
        assert studio.evaluate("postCount") == 0
        actual.append("commit")

    result = form._post_video(
        studio,
        studio.main_frame,
        JOB,
        guard,
        commit,
        seconds=2,
        progress=reporter(events),
    )
    assert "确认提交" in result
    assert actual == ["identity", "commit"]
    assert studio.evaluate("postCount") == 1
    assert events[0][1]["mode"] == "wait"


def test_changes_during_restarted_check_require_review(studio):
    studio.set_content(
        EDITOR
        + """<div id="late">Checks in progress</div>
      <script>setTimeout(()=>{document.querySelector('#late').remove();
      document.querySelector('[role=combobox]').innerText="Everyone";},730)</script>"""
    )
    with pytest.raises(form.StudioError, match="可见范围已变化"):
        form._post_video(
            studio,
            studio.main_frame,
            JOB,
            lambda: None,
            lambda: pytest.fail("commit before validation"),
            seconds=2,
        )
    assert studio.evaluate("postCount") == 0
