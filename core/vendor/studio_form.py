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

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

X = tomllib.loads(
    Path(__file__).with_name("selectors.toml").read_text(encoding="utf-8")
)
LABELS = {
    "everyone": ["Everyone", "Public", "所有人", "公开", "公開"],
    "friends": ["Friends", "好友", "朋友"],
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


@contextmanager
def editor_tour_handler(page):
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
        .filter(has=button)
    )

    def acknowledge(dialog):
        current = urlsplit(page.url)
        if (
            current.scheme == "https"
            and current.hostname
            in ("www.tiktok.com", "tiktok.com", "www.tiktokstudio.com")
            and current.path.rstrip("/")
            in ("/tiktokstudio/upload", "/creator-center/upload")
        ):
            dialog.get_by_role("button", name=label).click(timeout=3000)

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


def _remove_split_window(page):
    # Upstream _remove_split_window. Dismiss only the optional "Not now" tour.
    window_xpath = X["split_window"]
    window = page.locator(f"xpath={window_xpath}")
    if window.count() == 1 and window.is_visible():
        window.click(timeout=2000)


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


def _ensure_clickable(page, el, check, progress=None, *, wait_seconds=120):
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
                raise StudioError(
                    "页面提示仍遮挡操作区，等待处理超时，未提交。"
                ) from exc
            if not waiting:
                page.bring_to_front()
                if progress:
                    progress(
                        "请在 Chrome 中处理遮挡页面的提示，完成后会自动继续。不要手动点击发布。"
                    )
                waiting = True
            page.wait_for_timeout(300)
    if waiting and progress:
        progress("正在重新核对发布表单")
    check()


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


def _wait_checks(page, frame, check, step, seconds=640):
    # If enabled by the creator, let these checks finish. Never bypass a warning.
    deadline = time.monotonic() + seconds
    waiting = False
    labels = frame.get_by_text(
        re.compile(
            r"^(?:Checking in progress|Checks in progress|正在检查|检查中|檢查中)",
            re.IGNORECASE,
        )
    )
    while labels.evaluate_all(
        """els=>els.some(e=>e.getClientRects().length && !e.closest('[contenteditable],[role=textbox],textarea,[data-e2e*=caption]'))"""
    ):
        check()
        _check_upload_error(frame)
        if not waiting:
            step("正在等待 TikTok 完成音乐和内容检查，期间可以查看进度。")
            waiting = True
        if time.monotonic() >= deadline:
            raise StudioError(
                "TikTok 的发布前检查尚未完成，未点击发布。请查看 Studio。"
            )
        page.wait_for_timeout(650)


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
        "button[role='combobox']:text-matches('^(Everyone|Friends|Only you|Public|所有人|好友|仅自己)$','i')",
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

    def choose():
        options = frame.locator(
            "[role=option], [class*='select-item-option'], [role=menuitemradio]"
        )
        for i in range(options.count()):
            option = options.nth(i)
            if option.is_visible() and _matches(option, visibility):
                return option
        for label in LABELS[visibility]:
            options = frame.get_by_text(label, exact=True)
            if options.count() == 1 and options.is_visible():
                return options

    option = _wait(
        page, check, choose, 8, "这个账号未提供选中的可见范围，请调整后重试。"
    )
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


def _prepare_post(page, frame, job, check, progress=None):
    """Validate the editor without submitting anything, including in live diagnostics."""
    post_btn = _wait(
        page,
        check,
        lambda: _ready(frame),
        180,
        "发布按钮不可用，请检查 TikTok 的页面提示。",
    )
    post_btn.scroll_into_view_if_needed(timeout=6000)
    _ensure_clickable(page, post_btn, check, progress)
    if frame.locator('input[type="radio"][value="schedule"]:checked').count():
        raise StudioError("页面选择了定时发布，本工具只支持立即发布，已停止。")
    # Some Studio builds remove the file input after upload. If kept, check it again.
    files = frame.locator("input[type=file]").evaluate_all(
        "els=>els.flatMap(el=>Array.from(el.files).filter(f=>f.type.startsWith('video/')).map(f=>f.name))"
    )
    if files and files != [job["name"]]:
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
FACE_NOTICE = "TikTok 正在征求人脸和声音信息的使用授权"
PROMPT = "TikTok 弹出了额外确认窗口"
ISSUES = [
    (
        r"faces and voices|face and voice data|人脸.{0,10}声音|臉部.{0,10}聲音",
        FACE_NOTICE,
    ),
    (
        r"security check|verify (?:you|your identity)|complete the verification|captcha|安全验证|完成验证",
        "TikTok 要求完成安全验证",
    ),
    (r"re.upload this file|重新上传此文件|重新上傳此檔案", "TikTok 要求重新上传文件"),
    (r"copyright|music usage|版权|音乐使用", "TikTok 显示了音乐或版权提示"),
    (
        r"community guidelines|violat(?:ion|es)|社区自律公约|社区准则",
        "TikTok 显示了社区规则提示",
    ),
    (
        r"too many (?:requests|posts|uploads|attempts)|posting too (?:fast|frequently)|发布过于频繁|操作太频繁",
        "TikTok 提示操作过于频繁",
    ),
    (
        r"network error|connection failed|internet connection|网络错误|网络异常",
        "TikTok 提示网络连接异常",
    ),
    (
        r"couldn.t (?:post|upload)|unable to (?:post|upload)|failed to (?:post|upload)|(?:post|upload)(?:ing)? failed|can.t (?:post|upload)|发布失败|无法发布|上传失败",
        "TikTok 提示发布或上传失败",
    ),
    (
        r"something went wrong|try again later|出了点问题|稍后再试",
        "TikTok 报错并提示稍后再试",
    ),
]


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
      !e.closest('[contenteditable],textarea,[role=textbox],[data-e2e*=caption],a,button,[role=row],tr'))""",
        _studio_path(scope) in CONTENT_PATHS,
    )


def _notice(scope):
    # Reduce page text to predefined labels in memory. Neither raw messages
    # nor the page, account data, video paths or cookies go into diagnostics.
    items = scope.locator(NOTICES).evaluate_all(
        """(els, modals) => els.filter(el => el.getClientRects().length &&
          getComputedStyle(el).visibility === "visible" &&
          !el.closest('[contenteditable],textarea,[role=textbox],[data-e2e*=caption]'))
          .map(el => [el.matches(modals), (el.innerText || "").slice(0, 900)])""",
        MODALS,
    )
    dialog = any(m for m, _ in items)
    texts = [text for _, text in items]
    for pattern, hint in ISSUES:
        if any(re.search(pattern, text, re.IGNORECASE) for text in texts):
            return dialog, hint
    return dialog, (PROMPT if dialog else "")


def _plain_post_now(scope):
    # Only a plain final confirmation. Never accept rights, warning,
    # privacy changes or consent dialogs on behalf of the account holder.
    buttons = scope.get_by_role(
        "button", name=re.compile(r"^(Post now|立即发布)$", re.IGNORECASE)
    )
    if buttons.count() != 1 or not buttons.is_visible() or not _enabled(buttons):
        return None
    text = buttons.evaluate(
        """(e, modal) => e.closest(modal)?.innerText ?? ''""", MODALS
    )
    if not text or not re.fullmatch(
        r"(?:(?:post (?:this )?(?:video|post)(?: now)?|are you sure you want to post (?:this )?(?:video|post)(?: now)?|确认发布这条视频|确认发布)[?.？]?\s*)?(?:(?:cancel|取消)\s*)?(?:post now|立即发布)(?:\s*(?:cancel|取消))?",
        _normal(text),
        re.IGNORECASE,
    ):
        return None
    return buttons


def _wait_for_receipt(
    page, frame, job, seconds, progress, check=None, after_redirect=None
):
    end = time.monotonic() + seconds
    clicked_now = False
    last_hint = ""
    last_message = ""
    prompts_seen = set()
    waiting_for_user = False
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
        hint = ""
        dialog = False
        try:
            for scope in scopes:
                if _has_receipt(scope, job):
                    return "TikTok 网页已确认提交，请在 Studio 查看审核状态。"
                modal, reason = _notice(scope)
                dialog = dialog or modal
                hint = hint or reason
            if path in CONTENT_PATHS:
                hint = "已跳转到内容管理页，但未看到提交成功提示"
                if after_redirect:
                    confirm = after_redirect
                    after_redirect = None
                    verified = confirm()
                    if verified:
                        return verified
                    end = min(end, time.monotonic() + 5)
            elif not clicked_now and (not hint or hint == PROMPT):
                now = next(
                    (
                        b
                        for scope in scopes
                        if _studio_path(scope) in UPLOAD_PATHS
                        and (b := _plain_post_now(scope))
                    ),
                    None,
                )
                if now is not None:
                    if check:
                        check()
                    clicked_now = True
                    now.click(timeout=4000)
                    if progress:
                        progress("已点击立即发布，正在等待 TikTok 回执")
                    continue
        except PlaywrightError as exc:
            # Transient reads during navigation can be retried. Clicks cannot.
            if "Execution context was destroyed" not in str(
                exc
            ) and "Frame was detached" not in str(exc):
                raise
            page.wait_for_timeout(200)
            continue
        if hint:
            last_hint = hint
            if dialog and hint not in prompts_seen:
                prompts_seen.add(hint)
                page.bring_to_front()
                if seconds >= 90:
                    end = max(
                        end, time.monotonic() + (900 if hint == FACE_NOTICE else 180)
                    )
            if hint == FACE_NOTICE:
                message = (
                    hint
                    + "。请在 Chrome 中阅读并选择。Continue 表示同意，可能直接发布。不同意请选择 Go back。"
                )
            elif dialog:
                message = hint + "，请在 Chrome 中查看并处理提示，请勿重复发布。"
            else:
                message = hint + "，正在等待提交回执。"
        else:
            message = "正在等待 TikTok 回执，请勿再次点击发布。"
        if waiting_for_user and not dialog:
            end = min(end, time.monotonic() + seconds)
        waiting_for_user = dialog
        if progress and last_message != message:
            progress(message)
            last_message = message
        if dialog and check and path in UPLOAD_PATHS:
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
