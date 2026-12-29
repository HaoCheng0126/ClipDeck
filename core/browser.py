"""One dedicated, visible Chrome user-data directory per account."""

import re
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

import receipts
import settings
from playwright.sync_api import Error, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from vendor import studio_form as form
from vendor.studio_form import StudioError

BASE = "https://www.tiktok.com"
UPLOAD = BASE + "/tiktokstudio/upload?lang=en"
LOGIN = BASE + "/login?lang=en"
CONTENT = BASE + "/tiktokstudio/content?lang=en"
HANDLE = re.compile(r"[\w.]{1,50}", re.UNICODE)


def trusted(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.hostname in (
        "www.tiktok.com",
        "www.tiktokstudio.com",
        "tiktok.com",
    )


# Only read the signed-in account, never a random @link or a viewed author's name.
OWNER_JS = r"""() => {
  const names = new Set();
  function put(s) {
    if (s && typeof s === 'string' && /^@?[\p{L}\p{N}_.]{1,50}$/u.test(s.trim()))
      names.add(s.trim().replace(/^@/,'').toLowerCase());
  }
  for(const el of document.querySelectorAll('[data-e2e="nav-profile"], [data-e2e="nav-profile-link"],[data-e2e="profile-icon"],[data-e2e="profile-menu-profile"]')) {
    const a = el.closest('a') || el.querySelector('a');
    if(a && a.origin === location.origin) put(decodeURIComponent(a.pathname.match(/^\/@([^/]+)\/?$/)?.[1] || ''));
  }
  // TikTok's app-context.user is the viewer. user-detail is the page author and is never used.
  for (const id of ['__UNIVERSAL_DATA_FOR_REHYDRATION__','SIGI_STATE']) {
    try {
      const data = JSON.parse(document.getElementById(id)?.textContent || '{}');
      const ctx = data?.__DEFAULT_SCOPE__?.['webapp.app-context'] || data?.AppContext;
      if(ctx?.isLogin !== false && ctx?.isLoggedIn !== false) put(ctx?.user?.uniqueId);
    } catch {}
  }
  const owner = [...document.querySelectorAll('button,[data-e2e="edit-profile"],[data-e2e="edit-profile-entrance"]')]
    .some(el=>el.getClientRects().length && (/^(Edit profile|编辑资料|编辑个人资料|編輯個人資料)$/i.test(el.innerText.trim()) || el.dataset.e2e?.startsWith('edit-profile')));
  const match = location.pathname.match(/^\/@([^/]+)\/?$/);
  if(owner && match) put(decodeURIComponent(match[1]));
  return [...names];
}"""


def owner(page):
    if not trusted(page.url):
        return ""
    try:
        found = page.evaluate(OWNER_JS)
    except Error:
        return ""
    if len(found) > 1:
        raise StudioError("网页同时显示了不同的登录账号，请重新登录核对。")
    return found[0] if found and HANDLE.fullmatch(found[0]) else ""


@contextmanager
def chrome(profile):
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    with sync_playwright() as p:
        try:
            ctx = p.chromium.launch_persistent_context(
                str(profile),
                executable_path=settings.chrome_binary(),
                channel=None if settings.chrome_binary() else "chrome",
                headless=False,
                no_viewport=True,
                locale="en-US",
                args=["--window-size=1180,820"],
                accept_downloads=False,
            )
        except Error as e:
            raise StudioError(
                "Chrome 无法启动。请检查安装，或关闭该账号遗留的专用窗口后重试。"
            ) from e
        ctx.set_default_timeout(7500)
        ctx.set_default_navigation_timeout(45000)
        try:
            yield ctx
        finally:
            try:
                ctx.close()
            except Error:
                pass


class PageLoadError(StudioError):
    """Navigation failed before the expected page could be read."""


def visit(page, url, timeout=40000):
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    except Error as e:
        if page.is_closed():
            raise StudioError("TikTok 窗口已关闭，操作已停止。") from e
        code = re.search(r"net::(ERR_[A-Z0-9_]+)", str(e))
        cause = (
            code.group(1)
            if code
            else "加载超时"
            if isinstance(e, PlaywrightTimeout)
            else "加载中断"
        )
        raise PageLoadError(f"TikTok 页面打开失败（{cause}），请检查网络连接。") from e


def profile_audiences(tab, handle):
    """Only after authenticating the owner. Read a single boolean, never account JSON."""
    if not isinstance(tab.url, str) or not trusted(tab.url):
        return None
    try:
        private = tab.evaluate(
            """expected => {
            try {
                const data=JSON.parse(document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__')?.textContent || '{}');
                const user=data?.__DEFAULT_SCOPE__?.['webapp.user-detail']?.userInfo?.user;
                if (user?.uniqueId?.toLowerCase() === expected && typeof user?.privateAccount === 'boolean')
                    return user.privateAccount;
            } catch {}
            return null;
        }""",
            handle,
        )
    except Error:
        return None
    if type(private) is bool:
        return ["followers" if private else "everyone", "friends", "only_you"]
    return None


def login(profile, expected, check, notify, studio=False):
    with chrome(profile) as ctx:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if studio:
            notify("正在核对登录账号")
            confirm_owner(ctx, expected, check, notify)
        visit(
            page,
            CONTENT
            if studio
            else (BASE + "/@" + expected + "?lang=en" if expected else LOGIN),
        )
        end = time.monotonic() + 900
        notify(
            "请在 Chrome 登录，必要时点 Profile（个人主页）。识别到账号后会自动返回。"
            if not studio
            else "请在 Chrome 查看内容，核对后关闭该专用窗口。"
        )
        while ctx.pages and time.monotonic() < end:
            focus_if_requested(check, ctx.pages[-1])
            check()
            if not studio:
                for tab in reversed(ctx.pages):
                    handle = owner(tab)
                    if handle:
                        if expected and handle != expected:
                            raise StudioError(
                                f"检测到 @{handle}，与 @{expected} 不一致。请移除后重新添加。"
                            )
                        if hasattr(notify, "audiences"):
                            options = profile_audiences(tab, handle)
                            if not options:
                                notify("正在核对账号和可见范围")
                                options = confirm_owner(ctx, handle, check, notify)
                            if options:
                                notify.audiences(options)
                        return handle
            try:
                ctx.pages[-1].wait_for_timeout(800)
            except (Error, IndexError):
                break
        if not studio:
            raise StudioError(
                "未识别到登录账号。请重试，登录后在窗口中打开自己的个人主页。"
            )


def focus_if_requested(check, page):
    flag = getattr(getattr(check, "__self__", None), "focus", None)
    if flag and flag.is_set() and not page.is_closed():
        flag.clear()
        try:
            page.bring_to_front()
        except Error:
            pass


def confirm_owner(ctx, handle, check, progress=None):
    tab = ctx.new_page()
    try:
        # Only retry read-only navigation. Never retry an upload, a submit or
        # an identity mismatch. A closed window is treated as a stop signal.
        for attempt in range(2):
            check()
            try:
                visit(tab, BASE + "/@" + handle + "?lang=en")
                break
            except PageLoadError as exc:
                if attempt:
                    raise StudioError(f"核对账号时{exc} 未提交。") from exc
                if progress:
                    progress("账号主页加载中断，正在重新核对登录账号")
                tab.wait_for_timeout(1200)

        def verify():
            focus_if_requested(check, tab)
            return owner(tab)

        if not owner(tab) and (
            "/login" in tab.url
            or tab.get_by_role(
                "button", name=re.compile("^(Log in|登录|登入)$", re.IGNORECASE)
            ).count()
        ):
            if progress:
                progress(f"请在 Chrome 登录 @{handle}，登录后打开自己的个人主页。")
            timeout = 300
        else:
            timeout = 35
        actual = form._wait(
            tab,
            check,
            verify,
            timeout,
            f"无法确认 @{handle} 的登录状态。请在账号管理检查登录或完成验证。",
        )
        if actual != handle:
            raise StudioError(f"检测到 @{actual}，分配目标为 @{handle}，已拦截。")
        return profile_audiences(tab, handle)
    finally:
        if not tab.is_closed():
            tab.close()


def studio_snapshot(ctx, handle, check, seconds=4, post_id=""):
    """Read-only result check, independent of the mutable upload form."""
    tab = ctx.new_page()
    try:
        visit(tab, CONTENT, timeout=12000)
        current = owner(tab)
        if current and current != handle:
            raise StudioError("Studio 显示了其他账号，请检查登录。")
        return receipts.inspect(tab, handle, seconds, check, post_id)
    finally:
        if not tab.is_closed():
            tab.close()


def refresh_receipt(profile, handle, post_id, step, check):
    if not receipts.canonical(handle, post_id):
        raise StudioError("没有可核对的作品链接，请在 Studio 查看。")
    with chrome(profile) as ctx:
        step("核对登录账号")
        confirm_owner(ctx, handle, check, step)
        step("正在查看 Studio 中这条作品的可见范围")
        data = studio_snapshot(ctx, handle, check, 10, post_id)
        if not data or post_id not in data.rows:
            raise StudioError(
                "未在 Studio 当前列表找到该作品，已保留原记录。请打开 Studio 查看。"
            )
        return data.rows[post_id]["status"]


def find_receipt(profile, job, step, check):
    before = receipts.restore(job.get("before"))
    if not before:
        raise StudioError("缺少提交前的参照，请手动到 Studio 核对。")
    handle = job["handle"]
    with chrome(profile) as ctx:
        step("核对登录账号")
        confirm_owner(ctx, handle, check, step)
        step("正在比对 Studio 中新增的作品、文案和时长")
        after = studio_snapshot(ctx, handle, check, 10)
        row = receipts.match(job, before, after)
        if not row:
            raise StudioError(
                "未能匹配到唯一的新作品。已保留原记录，请打开 Studio 人工核对。"
            )
        return row


# A submitted post often appears as "Under review" before Studio shows its
# audience. A known ID is safe to re-read. Never revisit the upload page here.
REVIEW_DELAYS = (8, 15, 25, 45, 60)


def follow_review(ctx, job, step, check):
    handle, vid = job["handle"], job["postId"]
    if not receipts.canonical(handle, vid):
        raise StudioError("没有可核对的作品链接，请在 Studio 查看。")
    result = {"postId": vid, "postStatus": job["postStatus"]}
    for delay in REVIEW_DELAYS:
        check()
        step("已收到作品回执，正在等待 Studio 更新可见范围。只核对结果，不会重发。")
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline:
            check()
            if not ctx.pages:
                raise StudioError("核对窗口已关闭，未继续发布。")
            tab = ctx.pages[0]
            focus_if_requested(check, tab)
            tab.wait_for_timeout(
                min(400, max(1, int(1000 * (deadline - time.monotonic()))))
            )
        check()
        step("正在核对 Studio 中同一条作品的可见范围")
        try:
            confirm_owner(ctx, handle, check, step)
            snap = studio_snapshot(ctx, handle, check, 8, vid)
        except (PageLoadError, Error):
            continue
        if not snap or vid not in snap.rows:
            continue
        status = snap.rows[vid]["status"]
        if status in form.LABELS or status == "removed":
            return {"postId": vid, "postStatus": status}
    return result


def publish(ctx, job, step, check, commit):
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    before = None

    def capture():
        nonlocal before
        step("正在读取发布前的作品列表")
        try:
            before = studio_snapshot(ctx, job["handle"], check, 7)
        except (PageLoadError, Error):
            # Never fail a valid editor simply because the optional list was unavailable.
            before = None
        if hasattr(step, "baseline"):
            step.baseline(before)
        page.bring_to_front()

    with form.editor_tour_handler(page, step):
        frame, guard, final_check = prepare_editor(ctx, page, job, step, check, capture)

        def before_post():
            final_check()
            commit()

        def after_redirect():
            step("已进入 Studio，正在核对新作品")
            if not before:
                return None
            end = time.monotonic() + 10
            while time.monotonic() < end and not page.is_closed():
                try:
                    row = receipts.match(
                        job, before, receipts.read(page, job["handle"])
                    )
                    if row:
                        return row
                except Error:
                    pass
                page.wait_for_timeout(400)
            return None

        message = form._post_video(
            page,
            frame,
            job,
            guard,
            before_post,
            progress=step,
            after_redirect=after_redirect,
        )
        # Persist explicit acceptance before any optional read-only follow-up.
        result = message if isinstance(message, dict) else None
        if hasattr(step, "accepted"):
            step.accepted(
                "Studio 已收录作品，正在核对可见范围。" if result else message
            )
        timed = job.get("schedule", {}).get("timed")
        if not before or (result and (timed or result["postStatus"] in form.LABELS)):
            return message
        step("已收到回执，正在查找这条作品")
        try:
            if not result:
                if form._studio_path(page) not in form.CONTENT_PATHS:
                    page.wait_for_timeout(900)
                if form._studio_path(page) in form.CONTENT_PATHS:
                    result = after_redirect()
            for attempt in range(3):
                if result and (timed or result["postStatus"] in form.LABELS):
                    break
                check()
                if attempt:
                    page.wait_for_timeout(2200 * attempt)
                after = studio_snapshot(ctx, job["handle"], check, 7)
                match = receipts.match(job, before, after)
                if match and (not result or match["postId"] == result["postId"]):
                    result = match
        except (Error, StudioError):
            pass
        return result or message


def prepare_editor(ctx, page, job, step, check, before_upload=None):
    expected = job["handle"]
    step("正在核对账号")
    options = confirm_owner(ctx, expected, check, step)
    if options and hasattr(step, "audiences"):
        step.audiences(options, "profile")
    if options and job.get("visibility") not in options:
        raise form.PauseBatch("账号可见范围已变化，未上传。请重新选择。")
    check()
    if before_upload:
        before_upload()
    check()
    step("正在打开 TikTok Studio")
    visit(page, UPLOAD)

    def guard():
        focus_if_requested(check, page)
        check()
        if form._studio_path(page) not in form.UPLOAD_PATHS:
            raise StudioError("未进入上传页。请在账号管理检查登录状态和账号发布权限。")

    def verify_upload(target):
        guard()
        if (
            not trusted(target.url)
            or owner(target) not in ("", expected)
            or owner(page) not in ("", expected)
        ):
            raise StudioError("上传窗口与分配目标不一致，未发送视频。")

    guard.focus = lambda: focus_if_requested(check, page)

    def recheck_after_prompt():
        guard()
        step("正在重新核对登录账号")
        confirm_owner(ctx, expected, guard, step)
        page.bring_to_front()
        guard()

    guard.verify_upload = verify_upload
    guard.reconfirm = recheck_after_prompt
    guard()
    actual = owner(page)
    if actual and actual != expected:
        raise StudioError("Studio 中的账号与分配目标不一致，已停止。")
    step("正在上传和处理视频")
    frame = form._set_video(page, job["path"], trusted, guard, step)
    step("正在填写视频文案")
    form._set_description(page, frame, job["caption"], guard, step)
    step("正在设置可见范围")
    form._set_visibility(page, frame, job["visibility"], guard, step)
    form._wait_checks(page, frame, guard, step)
    step("提交前再次核对账号")
    confirm_owner(ctx, expected, guard, step)
    page.bring_to_front()

    def final_check():
        guard()
        if (
            not trusted(frame.url)
            or owner(page) not in ("", expected)
            or owner(frame) not in ("", expected)
        ):
            raise StudioError("发布页面或登录账号已变化，未提交。")

    def reconfirm():
        recheck_after_prompt()
        try:
            final_check()
        except StudioError as error:
            raise StudioError("二次确认时页面或账号已变化，已停止自动确认。") from error

    guard.reconfirm = reconfirm
    step("正在检查发布按钮和表单")
    return frame, guard, final_check
