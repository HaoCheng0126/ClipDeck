"""ClipDeck adaptation of wkaisertexas/tiktok-uploader, upload.py.
Copyright 2024 William Kaiser. MIT, see tiktok-uploader.LICENSE.
The page passed to these routines belongs to a private persistent Chrome
profile. No credential handling and no browser masking from upstream.
"""

import re
import time
import tomllib
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import studio_prompts as prompts
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

X = tomllib.loads(
    Path(__file__).with_name("selectors.toml").read_text(encoding="utf-8")
)
LABELS = {
    "everyone": ["Everyone", "Public", "所有人", "公开", "公開"],
    "followers": ["Followers", "Your followers", "粉丝", "粉絲", "关注者", "追蹤者"],
    "friends": ["Friends", "好友", "朋友", "互关好友", "互相關注的朋友"],
    "only_you": [
        "Only you",
        "Only me",
        "Private",
        "仅自己",
        "仅自己可见",
        "只有你",
        "只有自己",
        "僅自己",
    ],
}


class StudioError(Exception):
    """Only these messages are intended for the UI."""


class PauseBatch(StudioError):
    """A blocking prompt before submission. Do not start another upload."""


def _inform(progress, message, mode, deadline=None, *, text="", hint=""):
    if not progress:
        return
    if not hasattr(progress, "assist"):
        progress(message)
        return
    info = {"mode": mode}
    if deadline is not None:
        info["until"] = int(time.time() + max(0, deadline - time.monotonic()))
    if mode == "manual" and text:
        info["excerpt"] = prompts.preview(text, hint)
        if hint == prompts.PROMPT and info["excerpt"]:
            info["suggestion"] = prompts.suggest(text)
    progress.assist(message, info)


@contextmanager
def editor_tour_handler(page, progress=None):
    """Handle Studio's editorial tour, including when it appears mid-action.

    Require the specific tour, title and acknowledgement together. Other
    consent, content checks and security dialogs must remain under user control.
    """
    label = re.compile(r"^(Got it|知道了|我知道了)$", re.IGNORECASE)
    button = page.get_by_role("button", name=label)
    # The overlay lives in #react-joyride-portal, while the actual tooltip
    # and button are rendered in a sibling #react-joyride-step-N container.
    tour = (
        page.locator('.react-joyride__tooltip[role="alertdialog"]:visible')
        .filter(
            has_text=re.compile(
                r"New editing features added|新增编辑功能|新增編輯功能", re.IGNORECASE
            )
        )
        .filter(has=button, has_not_text=prompts.SENSITIVE)
    )

    def acknowledge(dialog):
        current = urlsplit(page.url)
        if (
            current.scheme == "https"
            and current.hostname
            in ("www.tiktok.com", "tiktok.com", "www.tiktokstudio.com")
            and current.path.rstrip("/")
            in ("/tiktokstudio/upload", "/creator-center/upload")
        ) and (
            dialog.locator("input,select,textarea,a[href],[role=checkbox]").count() == 0
        ):
            dialog.get_by_role("button", name=label).click(timeout=3000)
            _inform(progress, "已关闭 TikTok 的编辑功能引导。", "tour")

    page.add_locator_handler(tour, acknowledge)
    try:
        yield
    finally:
        if not page.is_closed():
            page.remove_locator_handler(tour)


def _find(scope, *selectors):
    for sel in selectors:
        loc = scope.locator(sel)
        for n in range(min(loc.count(), 6)):
            el = loc.nth(n)
            if el.is_visible():
                return el
    return None


def _wait(page, check, cond, seconds, why):
    end = time.monotonic() + seconds
    while True:
        check()
        result = cond()
        if result:
            return result
        if time.monotonic() >= end:
            raise StudioError(why)
        page.wait_for_timeout(350)


def _video_input(page, trusted):
    for frame in page.frames:
        if not trusted(frame.url):
            continue
        inputs = frame.locator("xpath=" + X["upload_video"])
        for i in range(inputs.count()):
            box = inputs.nth(i)
            accept = (box.get_attribute("accept") or "").lower()
            if (
                not accept
                or "video" in accept
                or ".mp4" in accept
                or accept in ("*", "*/*")
            ):
                return frame, box
    return None


def _check_upload_error(frame):
    """The Studio uploader can report an error even with a resolution label."""
    retry_text = re.compile(
        r"Re-upload this file|重新上传此文件|重新上傳此檔案", re.IGNORECASE
    )
    if (
        frame.locator(".upload-text-container:visible")
        .filter(has_text=retry_text)
        .count()
    ):
        raise StudioError("TikTok 提示视频需重新上传，本次未提交。请检查网络后再试。")
    if _find(frame, "[data-e2e='upload-error']"):
        raise StudioError("TikTok 未能处理这个视频，请检查格式和时长。")


def _ensure_clickable(
    page, el, check, progress=None, *, wait_seconds=prompts.HUMAN_SECONDS
):
    """Retry only the actionability check. A real send is never retried."""
    until = time.monotonic() + wait_seconds
    waiting = False
    while True:
        check()
        try:
            el.click(trial=True, timeout=3000)
            break
        except PlaywrightTimeout as exc:
            if "intercepts pointer events" not in str(exc):
                raise
            if time.monotonic() >= until:
                raise PauseBatch(
                    "页面提示仍遮挡操作区，等待处理超时，未提交。"
                ) from exc
            hint, excerpt, _ = _notices([page])
            kind = hint or prompts.PROMPT
            if kind == prompts.PENDING and kind != waiting:
                _inform(
                    progress, "正在等待 TikTok 完成检查，不会跳过检查。", "wait", until
                )
                waiting = kind
            elif kind != waiting:
                page.bring_to_front()
                _inform(
                    progress,
                    kind + "。请在 Chrome 中处理，完成后会自动继续。不要手动点击发布。",
                    "manual",
                    until,
                    text=excerpt,
                    hint=kind,
                )
                waiting = kind
            page.wait_for_timeout(300)
    if waiting and progress:
        progress("正在重新核对发布表单")
    check()
    return bool(waiting)


def _guard_overlay(page, frame, check, progress, seconds=prompts.HUMAN_SECONDS):
    """Never upload through another draft or send through a visible consent."""
    scopes = [page] if frame == page.main_frame else [page, frame]
    deadline = time.monotonic() + seconds
    last = ""
    while True:
        check()
        hint, text, target = _notices(scopes)
        if target is None:
            return bool(last)
        if hint != last:
            last = hint
            if hint == prompts.PENDING:
                _inform(
                    progress,
                    "正在等待 TikTok 检查结束，不会跳过检查。",
                    "wait",
                    deadline,
                )
            else:
                page.bring_to_front()
                advice = (
                    "。请在 Chrome 核对原稿，工作台不会自动丢弃或覆盖它。不要点击发布。"
                    if hint == prompts.DRAFT
                    else "。请在 Chrome 查看提示，处理后将重新核对。不要手动点击发布。"
                )
                _inform(
                    progress, hint + advice, "manual", deadline, text=text, hint=hint
                )
        if time.monotonic() >= deadline:
            raise PauseBatch("页面提示仍未处理，已暂停批次，未点击发布。")
        page.wait_for_timeout(380)


def _set_video(page, path, trusted, check, progress=None):
    # _set_video adapted to the embedded Studio form. Never re-upload on timeout.
    frame, upload_box = _wait(
        page,
        check,
        lambda: _video_input(page, trusted),
        90,
        "找不到视频上传框。请检查 Chrome 中的登录、地区限制或验证提示。",
    )
    check()
    if not trusted(frame.url):
        raise StudioError("上传页面已改变，未选择视频。")
    # File input selection does not invoke Playwright's actionability handlers.
    # Trigger the known editor tour handler without clicking the page.
    if page.locator('.react-joyride__tooltip[role="alertdialog"]:visible').count():
        try:
            page.locator("body").hover(trial=True, timeout=2300)
        except PlaywrightTimeout:
            pass
    if _guard_overlay(page, frame, check, progress):
        # A recovered draft is not a blank upload target, even if the file
        # input is still present elsewhere in the DOM.
        if _editor(frame) or _ready(frame):
            raise PauseBatch("Studio 正在编辑另一份草稿，已停止，未上传本条视频。")
        if hasattr(check, "reconfirm"):
            check.reconfirm()
    if hasattr(check, "verify_upload"):
        check.verify_upload(frame)
    upload_box.set_input_files(path, timeout=60000)

    last = None

    def processed():
        nonlocal last
        _check_upload_error(frame)
        label = frame.locator(".upload-text-container:visible")
        if label.count():
            t = label.first.inner_text(timeout=1200)
            if re.search(r"\bUploading\b|正在上传|上传中", t, re.IGNORECASE):
                percent = re.search(r"(\d{1,3})\s*%", t)
                if percent and progress and percent[1] != last:
                    last = percent[1]
                    progress(f"视频上传中 · {min(100, int(last))}%")
                return False
        if _find(
            frame,
            "xpath=" + X["process_confirmation"],
            "[data-e2e='upload-success']",
            "[class*='upload-success']",
        ):
            return True
        post = _find(frame, "xpath=" + X["post"])
        return post and _enabled(post) and _editor(frame)

    _wait(page, check, processed, 420, "等待上传或处理超时。请检查网络及视频格式。")
    return frame


def _checking(frame):
    # Scope text to visible, non-editable nodes. Caption and file names can
    # contain exactly the same text as a Studio check.
    return frame.get_by_text(prompts.PROGRESS).evaluate_all(
        """els => els.some(el => el.getClientRects().length &&
            getComputedStyle(el).visibility === 'visible' &&
            !el.closest('[contenteditable],[role=textbox],textarea,[data-e2e*=caption i],[data-e2e*=preview i],[class*=file-name i],[class*=filename i],a,button,[role=row],tr'))"""
    ) or frame.locator(
        ':is([data-e2e*="check" i],[class*="copyright-check" i],[class*="content-check" i]) '
        ":is([role=progressbar],[aria-busy=true],progress),"
        '[data-e2e*="check" i]:is([aria-busy=true],[role=progressbar])'
    ).evaluate_all("""els => els.some(el => {
            if (!el.getClientRects().length || getComputedStyle(el).visibility !== 'visible' ||
                el.closest('[aria-hidden=true],[contenteditable],[role=textbox],textarea,[data-e2e*=caption i]')) return false;
            if (el.getAttribute('aria-busy')==='true') return true;
            if (el.tagName==='PROGRESS') return el.position < 1;
            const value=el.getAttribute('aria-valuenow');
            const limit=Number(el.getAttribute('aria-valuemax') || 100);
            return value === null || !Number.isFinite(Number(value)) || !Number.isFinite(limit) || limit <= 0 || Number(value)<limit;
        })""")


def _wait_checks(page, frame, check, step, seconds=prompts.CHECK_SECONDS):
    # Allow a short render/settle interval so a late spinner or second
    # sequential check cannot be mistaken for an immediate all-clear.
    deadline = time.monotonic() + seconds
    waiting = False
    clear_since = None
    while True:
        check()
        _check_upload_error(frame)
        if _checking(frame):
            clear_since = None
            if not waiting:
                _inform(
                    step,
                    "正在等待 TikTok 完成音乐和内容检查，结束后自动继续。",
                    "wait",
                    deadline,
                )
                waiting = True
        else:
            clear_since = clear_since or time.monotonic()
            if time.monotonic() - clear_since >= 1.05:
                return
        if time.monotonic() >= deadline:
            raise PauseBatch("TikTok 的发布前检查尚未完成，未点击发布。请查看 Studio。")
        page.wait_for_timeout(380)


def _editor(frame):
    return _find(
        frame,
        '[data-e2e*="caption"] [contenteditable="true"]',
        ".public-DraftEditor-content[contenteditable=true]",
        "div[contenteditable=true][role=textbox]",
        "xpath=" + X["description"],
        'textarea[data-e2e*="caption"]',
    )


def _normal(text):
    return re.sub(r"\s+", " ", text.replace("\u200b", "")).strip()


def _text(el):
    return el.evaluate("el => el.value ?? el.innerText")


def _set_description(page, frame, description, check, progress=None):
    desc_locator = _wait(
        page, check, lambda: _editor(frame), 35, "没有找到文案输入框。"
    )
    _ensure_clickable(page, desc_locator, check, progress)
    if _normal(_text(desc_locator)) == _normal(description):
        return
    desc_locator.click(timeout=6000)
    desc_locator.press("ControlOrMeta+A")
    desc_locator.press("Backspace")
    if description:
        page.keyboard.insert_text(description)
    desc_locator.press("Escape")
    page.wait_for_timeout(450)
    if _normal(_text(desc_locator)) != _normal(description):
        raise StudioError(
            "页面文案和任务文案不同，已停止这条发布。请检查特殊字符与长度。"
        )


def _visibility_box(frame):
    dropdown_xpath = (
        "//div[@data-e2e='video_visibility_container']//button[@role='combobox']"
    )
    return _find(
        frame,
        f"xpath={dropdown_xpath}",
        "[data-e2e='video_visibility_container'] [role=combobox]",
        "[data-e2e='video_visibility_container'] button",
        "[data-e2e='video_visibility_container'] .tiktok-select-selector",
        "[data-e2e='video_visibility_container'] [class*='select-selector']",
        "[data-e2e='video_visibility_container'] [class*='SelectTrigger']",
        "[data-e2e='video_visibility_container'] [class*='Select__trigger']",
        "[data-e2e='video_visibility_container'] [class*='select-trigger']",
        '[data-e2e="video_visibility"]',
        "button[role='combobox']:text-matches('^(Everyone|Followers|Friends|Only you|Public|所有人|粉丝|好友|仅自己)$','i')",
    )


def _matches(el, visibility):
    if not el:
        return False
    # If a menu is expanded, several different audience names may be present.
    # Never interpret a list of options as a single selected audience.
    lines = {line.strip().casefold() for line in el.inner_text().splitlines()}
    active = {
        k
        for k, labels in LABELS.items()
        if lines.intersection(v.casefold() for v in labels)
    }
    return active == {visibility}


def _set_visibility(page, frame, visibility, check, progress=None):
    dropdown = _wait(
        page, check, lambda: _visibility_box(frame), 20, "无法识别可见范围，未发布。"
    )
    if _matches(dropdown, visibility):
        return
    _ensure_clickable(page, dropdown, check, progress)
    dropdown.click(timeout=5000)

    current = {k for k in LABELS if _matches(dropdown, k)}
    seen = set()

    def choose():
        options = frame.locator(
            "[role=option], [class*='select-item-option'], [role=menuitemradio]"
        )
        available = {}
        disabled = set()
        for i in range(options.count()):
            option = options.nth(i)
            if not option.is_visible():
                continue
            for key in LABELS:
                if _matches(option, key):
                    if (
                        option.is_disabled()
                        or option.get_attribute("aria-disabled") == "true"
                    ):
                        disabled.add(key)
                    else:
                        available[key] = option
        seen.clear()
        seen.update((set(available) | current) - disabled)
        if visibility in disabled:
            return None
        if visibility in available:
            return available[visibility]
        for label in LABELS[visibility]:
            matches = frame.get_by_text(label, exact=True)
            if (
                matches.count() == 1
                and matches.is_visible()
                and matches.is_enabled()
                and not matches.locator(
                    "xpath=ancestor-or-self::*[@aria-disabled='true' or @disabled]"
                ).count()
            ):
                return matches

    try:
        option = _wait(
            page, check, choose, 8, "这个账号未提供选中的可见范围，请调整后重试。"
        )
    except StudioError as exc:
        if "only_you" in seen and hasattr(progress, "audiences"):
            progress.audiences(seen)
        raise PauseBatch(str(exc)) from exc
    if (
        len(seen) >= 2
        and "only_you" in seen
        and visibility in seen
        and hasattr(progress, "audiences")
    ):
        progress.audiences(seen)
    option.scroll_into_view_if_needed(timeout=5000)
    option.click(timeout=5000)
    _wait(
        page,
        check,
        lambda: _matches(_visibility_box(frame), visibility),
        6,
        "可见范围未设置成功，未发布。",
    )


def _enabled(button):
    return (
        button.is_enabled()
        and button.get_attribute("data-disabled") not in ("true", "1")
        and button.get_attribute("aria-disabled") != "true"
    )


def _ready(frame):
    _check_upload_error(frame)
    if (
        frame.locator(".upload-text-container:visible")
        .filter(has_text=re.compile(r"\bUploading\b|正在上传|上传中", re.IGNORECASE))
        .count()
    ):
        return None
    post_btn = _find(frame, "xpath=" + X["post"], 'button[data-e2e="post-button"]')
    return post_btn if post_btn and _enabled(post_btn) else None


def _review_form(frame, job):
    if frame.locator('input[type="radio"][value="schedule"]:checked').count():
        raise StudioError(
            "Studio 页面切换到了平台定时发布。为避免与本机计划冲突，已停止。"
        )
    # Some Studio builds remove the file input after upload. If kept, check it again.
    files = frame.locator("input[type=file]").evaluate_all(
        "els=>els.flatMap(el=>Array.from(el.files).filter(f=>f.type.startsWith('video/')).map(f=>f.name))"
    )
    if files and files != [job.get("name")]:
        raise StudioError("页面视频与分配的视频不一致，未提交。")
    if files and job.get("size"):
        sizes = frame.locator("input[type=file]").evaluate_all(
            "els=>els.flatMap(el=>Array.from(el.files).filter(f=>f.type.startsWith('video/')).map(f=>f.size))"
        )
        if sizes != [job["size"]]:
            raise StudioError("页面视频大小与分配的视频不一致，未提交。")
    if not _matches(_visibility_box(frame), job["visibility"]):
        raise StudioError("可见范围已变化，未提交。")
    editor = _editor(frame)
    if not editor or _normal(_text(editor)) != _normal(job["caption"]):
        raise StudioError("文案未通过最终核对，未提交。")


def _prepare_post(page, frame, job, check, progress=None):
    """Validate the editor without submitting anything, including in live diagnostics."""
    deadline = None
    while True:
        post_btn = _wait(
            page,
            check,
            lambda: _ready(frame),
            180,
            "发布按钮不可用，请检查 TikTok 的页面提示。",
        )
        post_btn.scroll_into_view_if_needed(timeout=6000)
        was_blocked = _ensure_clickable(page, post_btn, check, progress)
        if _guard_overlay(page, frame, check, progress) or was_blocked:
            if hasattr(check, "reconfirm"):
                check.reconfirm()
            check()
            if not _ready(frame) or not _enabled(post_btn):
                raise PauseBatch("弹窗关闭后发布按钮已变化，未点击发布。")
        _review_form(frame, job)
        if _checking(frame):
            # Studio can start a second pass only when the post button scrolls
            # into view. This loop contains no real click or submission intent.
            if deadline is None:
                deadline = time.monotonic() + prompts.CHECK_SECONDS
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PauseBatch(
                    "TikTok 的发布前检查尚未完成，未点击发布。请查看 Studio。"
                )
            _wait_checks(page, frame, check, progress, seconds=remaining)
            _guard_overlay(page, frame, check, progress)
            if hasattr(check, "reconfirm"):
                check.reconfirm()
            if progress:
                progress("检查已结束，正在重新核对视频、文案和可见范围")
            continue
        check()
        if _has_receipt(frame, job) or (
            frame != page.main_frame and _has_receipt(page, job)
        ):
            raise StudioError("网页存在旧的提交提示，请重试。")
        return post_btn


UPLOAD_PATHS = ("/tiktokstudio/upload", "/creator-center/upload")
CONTENT_PATHS = ("/tiktokstudio/content", "/creator-center/content")
RECEIPT = re.compile(
    r"^(?:Your video has been posted|Video posted|Post published|Your post has been uploaded|"
    r"Your video has been uploaded|Video published|Post uploaded|Your post has been published|"
    r"已发布视频|视频发布成功|视频已发布|作品发布成功|作品已发布)[.!！。]?$",
    re.IGNORECASE,
)
MODALS = '[role="dialog"],[role="alertdialog"],[aria-modal="true"],[class*="modal-content" i],[class*="modal__content" i],[class*="TUXModal"]'
NOTICES = (
    MODALS
    + ',[role="alert"],[role="status"],[class*="toast" i],[class*="notice" i],[data-e2e="upload-error"],.upload-text-container'
)


def _studio_path(scope):
    url = urlsplit(scope.url)
    if url.scheme == "https" and url.hostname in (
        "www.tiktok.com",
        "tiktok.com",
        "www.tiktokstudio.com",
    ):
        return url.path.rstrip("/")
    return ""


def _has_receipt(scope, job):
    # Text in a caption, preview, or content list is not a confirmation.
    if RECEIPT.fullmatch(_normal(job["caption"])):
        return False
    return scope.get_by_text(RECEIPT).evaluate_all(
        """(nodes, contentList) => nodes.some(e =>
      e.getClientRects().length && getComputedStyle(e).visibility === 'visible' &&
      (!contentList || e.closest('[role=status],[role=alert],[class*=toast i],[class*=notice i]')) &&
      !e.closest('[contenteditable],textarea,[role=textbox],[data-e2e*=caption],a,button,[role=row],tr,[role=dialog],[role=alertdialog],[aria-modal=true],[class*=modal-content i],[class*=TUXModal]'))""",
        _studio_path(scope) in CONTENT_PATHS,
    )


def _notices(scopes):
    """Find the outermost dialog, with alerts as a separate safety veto."""
    dialogs, alerts = [], []
    extra_warning = False
    for scope in scopes:
        items = scope.locator(NOTICES).evaluate_all(
            """(els, modals) => {
                const visible = el => el.getClientRects().length && getComputedStyle(el).visibility === 'visible';
                const nodes = els.filter(e => visible(e) &&
                    !e.closest('[contenteditable],textarea,[role=textbox],[data-e2e*=caption i],a,[role=row],tr'));
                const roots = nodes.filter(e => e.matches(modals));
                return nodes.filter(e => !roots.some(m => m !== e && m.contains(e)))
                    .map(e=>[e.matches(modals), (e.innerText || '').slice(0,1400),
                        !!e.querySelector('input,textarea,[contenteditable],iframe,[role=textbox]'),
                        e.getAttribute('role') === 'alert']);
            }""",
            MODALS,
        )
        for modal, text, private, warning in items:
            if modal:
                dialogs.append((scope, text, private))
            else:
                alerts.append(text)
                extra_warning = extra_warning or (warning and bool(text.strip()))
    alert = prompts.reason(" ".join(alerts))
    if not dialogs:
        return alert, "", None
    if len(dialogs) != 1:
        return prompts.PROMPT, "", False
    scope, text, private = dialogs[0]
    hint = prompts.reason(text)
    # A warning in a second scope must not authorize a confirmation elsewhere.
    if alert and not hint:
        hint = alert
    if alert and alert != prompts.PENDING and hint == prompts.PENDING:
        hint = alert
    return (
        hint or prompts.PROMPT,
        ("" if private else text),
        (False if alert or extra_warning else scope),
    )


def _plain_post_now(scope, visibility=""):
    if _studio_path(scope) not in UPLOAD_PATHS or visibility not in LABELS:
        return None
    # Scope by dialog, never by button label on the whole page. Pin the exact
    # element so Playwright cannot resolve it to a replacement during a rerender.
    buttons = scope.locator(MODALS).get_by_role("button", name=prompts.POST_BUTTON)
    if buttons.count() != 1 or not buttons.is_visible() or not _enabled(buttons):
        return None
    element = buttons.element_handle(timeout=700)
    data = element.evaluate(
        """(button, selector) => {
            let modal = button.closest(selector);
            if (!modal || !button.isConnected || button.tagName !== 'BUTTON') return;
            while (modal.parentElement?.closest(selector)) modal=modal.parentElement.closest(selector);
            if (modal.closest('[contenteditable],[role=textbox],[data-e2e*=caption i],[role=row],tr,a') ||
                modal.querySelector('a,form,input,img,video,canvas,iframe,select,textarea,[contenteditable],[role=checkbox],[role=switch],[role=radio],[aria-describedby],[aria-labelledby],[role=button]:not(button)') ||
                modal.hasAttribute('aria-describedby') || modal.hasAttribute('aria-labelledby') ||
                modal.hasAttribute('aria-label') || modal.innerText.length>320) return;
            const buttons = Array.from(modal.querySelectorAll('button'));
            if (!buttons.includes(button) || buttons.some(b => !b.getClientRects().length ||
                (b.getAttribute('aria-label') || b.innerText).trim()!==b.innerText.trim())) return;
            const copy = modal.cloneNode(true);
            copy.querySelectorAll('button').forEach(b=>b.replaceWith(' '));
            // Insert boundaries between block elements without splitting words in spans.
            copy.querySelectorAll('p,div,h1,h2,h3,h4,h5,strong,br').forEach(n=>n.after(' '));
            return [copy.textContent, buttons.map(b=>b.innerText)];
        }""",
        MODALS,
    )
    if data and prompts.plain_confirmation(*data, visibility):
        return element
    element.dispose()
    return None


def _manual_message(hint):
    if hint == prompts.FACE_NOTICE:
        return (
            hint
            + "。请在 Chrome 中阅读并选择。Continue 表示同意，可能直接发布。不同意请选择 Go back。"
        )
    if hint in (prompts.RIGHTS, prompts.COPYRIGHT):
        return (
            hint
            + "。请在 Chrome 核对使用权及提示原文。确认可能直接发布，请勿再点 Post。"
        )
    if hint == prompts.SECURITY:
        return hint + "。请在 Chrome 中本人完成验证，工作台会继续查看回执。"
    if hint == prompts.DRAFT:
        return hint + "。请在 Chrome 核对原稿，工作台不会自动丢弃或重发。"
    if hint == prompts.AUDIENCE:
        return hint + "。请在 Chrome 核对，范围不符时停止批次。"
    return hint + "。请在 Chrome 核对提示，处理后会自动查回执。请勿再次点击发布。"


def _wait_for_receipt(
    page, frame, job, seconds, progress, check=None, after_redirect=None
):
    end = time.monotonic() + seconds
    clicked_now = False
    last_hint = ""
    last_message = ""
    prompts_seen = set()
    was_blocked = False
    manual_seen = False
    while time.monotonic() < end:
        if page.is_closed():
            raise StudioError("发布窗口已关闭，无法确认提交结果。")
        if check and hasattr(check, "focus"):
            check.focus()
        path = _studio_path(page)
        if path not in UPLOAD_PATHS + CONTENT_PATHS:
            raise StudioError("发布后页面已变化，无法确认提交结果。")
        scopes = [page]
        if frame != page.main_frame and not frame.is_detached() and _studio_path(frame):
            scopes.append(frame)
        try:
            for scope in scopes:
                if _has_receipt(scope, job):
                    return "TikTok 网页已确认提交，请在 Studio 查看审核状态。"
            hint, excerpt, target = _notices(scopes)
            dialog = target is not None
            if (
                dialog
                and path in UPLOAD_PATHS
                and prompts.conflicting_audience(excerpt, job.get("visibility"))
            ):
                raise StudioError("弹窗中的可见范围与清单不一致，已停止自动确认。")
            if clicked_now and dialog and hint == prompts.PROMPT:
                # Some builds leave the button visible while the first request
                # is in flight. Do not invite the creator to click it again.
                dialog = False
                hint = ""
            if path in CONTENT_PATHS:
                hint = "已跳转到内容管理页，但未看到提交成功提示"
                if after_redirect:
                    confirm = after_redirect
                    after_redirect = None
                    verified = confirm()
                    if verified:
                        return verified
                    end = min(end, time.monotonic() + 5)
            elif (
                target
                and hint == prompts.PROMPT
                and not clicked_now
                and not manual_seen
                and check is not None
                and getattr(progress, "auto_confirm", True) is True
                and job.get("visibility") in LABELS
                and not frame.is_detached()
            ):
                candidate = _plain_post_now(target, job["visibility"])
                if candidate is not None:
                    candidate.dispose()
                    if check:
                        check()
                    if _checking(frame):
                        hint = prompts.PENDING
                    else:
                        # A normal confirmation may follow an extended wait.
                        # Re-read the active identity, file, caption and audience.
                        if check and hasattr(check, "reconfirm"):
                            check.reconfirm()
                        try:
                            _review_form(frame, job)
                        except StudioError as error:
                            raise StudioError(
                                "二次确认时表单与清单不一致，已停止自动确认。"
                            ) from error
                        current, _, active = _notices(scopes)
                        if (
                            current != prompts.PROMPT
                            or active is not target
                            or _checking(frame)
                        ):
                            page.wait_for_timeout(150)
                            continue
                        now = _plain_post_now(target, job["visibility"])
                        if now is None:
                            continue
                        if check:
                            check()
                        clicked_now = True
                        last_hint = ""
                        now.click(timeout=4000)
                        _inform(
                            progress,
                            "已按清单自动确认发布，正在等待 TikTok 回执。",
                            "auto",
                        )
                        last_message = ""
                        continue
        except PlaywrightError as exc:
            # Transient reads during navigation can be retried. Clicks cannot.
            if "Execution context was destroyed" not in str(
                exc
            ) and "Frame was detached" not in str(exc):
                raise
            page.wait_for_timeout(200)
            continue

        pending = hint == prompts.PENDING
        blocked = dialog or pending
        if hint:
            last_hint = hint
        if blocked and hint not in prompts_seen:
            prompts_seen.add(hint)
            if seconds >= 90:
                extension = prompts.CHECK_SECONDS if pending else prompts.HUMAN_SECONDS
                end = max(end, time.monotonic() + extension)
            if not pending:
                page.bring_to_front()
        if was_blocked and not blocked:
            end = min(end, time.monotonic() + seconds)
        was_blocked = blocked
        if pending:
            message = hint + "。正在自动等待，不会跳过检查或点击「仍然发布」。"
            mode = "wait"
        elif dialog:
            manual_seen = True
            message = _manual_message(hint)
            if (
                hint == prompts.PROMPT
                and target
                and getattr(progress, "auto_confirm", True) is False
            ):
                message = "本批次关闭了自动确认。请在 Chrome 阅读弹窗，处理后会自动查回执。请勿再次点击发布。"
            mode = "manual"
        else:
            message = (
                hint + "，正在等待提交回执。"
                if hint
                else "正在等待 TikTok 回执，请勿再次点击发布。"
            )
            mode = ""
        message_key = (
            message,
            prompts.preview(excerpt, hint) if mode == "manual" else "",
        )
        if progress and last_message != message_key:
            if mode:
                _inform(progress, message, mode, end, text=excerpt, hint=hint)
            else:
                progress(message)
            last_message = message_key
        if blocked and check and path in UPLOAD_PATHS:
            check()
        # "Video published" can disappear almost immediately on navigation.
        page.wait_for_timeout(120 if path in UPLOAD_PATHS else 400)
    if last_hint:
        raise StudioError(f"{last_hint}，未收到明确的提交回执。")
    raise StudioError("已点击发布，但未收到明确的提交回执。")


def _post_video(
    page, frame, job, check, commit, seconds=90, progress=None, after_redirect=None
):
    post_btn = _prepare_post(page, frame, job, check, progress)
    # Durable intent before any possible click. Never fall back to an arbitrary primary button.
    commit()
    post_btn.click(timeout=12000)
    if progress:
        progress("已点击发布，正在等待 TikTok 回执")
    return _wait_for_receipt(page, frame, job, seconds, progress, check, after_redirect)
