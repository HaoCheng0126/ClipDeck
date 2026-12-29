"""ClipDeck on 127.0.0.1. No external listeners, telemetry or remote file URLs."""

import argparse
import json
import os
import re
import secrets
import signal
import sys
import tempfile
import threading
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import planner
import settings
import storage
from queue_store import EDITABLE, LABELS, Desk, StudioError, digest, require

PORT = 17963
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "web"
MIME = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".ico": "image/x-icon",
}
ACTIONS = {
    "edit",
    "assign",
    "distribute",
    "cancelPlan",
    "forget",
    "login",
    "studio",
    "publish",
    "resolve",
    "focus",
    "check",
    "stop",
    "receipt",
    "remove",
}


def preflight(desk, ids):
    with desk.lock:
        require(not desk.busy, "请等待当前任务完成。")
        items = [dict(j) for j in desk.get(ids)]
        require(
            all(j["status"] in EDITABLE for j in items),
            "所选任务状态已变化，请重新核对。",
        )
        snapshot = desk.snapshot()
    rows = {j["id"]: j for j in snapshot["jobs"]}
    accounts = {a["id"]: a for a in snapshot["accounts"]}
    checks = {}
    seen = set()
    for j in items:
        why = ""
        if not j["account"]:
            why = "请选择发布账号"
        elif j["visibility"] not in LABELS:
            why = "请选择可见范围"
        elif planner.problem(j, accounts.get(j["account"], {})):
            why = planner.problem(j, accounts.get(j["account"], {}))
        elif (
            j["account"] in rows[j["id"]]["blocked"]
            or (j["account"], j["hash"]) in seen
        ):
            why = "相同视频已有提交或待核对记录"
        else:
            try:
                if digest(j["path"]) != j["hash"]:
                    why = "文件已更改，请重新导入后确认。"
            except OSError:
                why = "找不到原视频，请重新定位。"
        seen.add((j["account"], j["hash"]))
        if why:
            checks[j["id"]] = why
    return {
        "issues": checks,
        "chrome": snapshot["chrome"],
        "revision": snapshot["revision"],
    }


class WebServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, home, port=PORT, web_root=ROOT):
        self.home = Path(home).resolve()
        self.static = Path(web_root)
        self.secret = secrets.token_urlsafe(32)
        self.media_key = secrets.token_hex(16)
        self.session = settings.Session(self.home)
        try:
            super().__init__(("127.0.0.1", port), Handler)
            self.origin = f"http://127.0.0.1:{self.server_port}"
            self.desk = Desk(self.home, lambda _: None)
            storage.sweep(self.desk)
            self.io_lock = threading.Lock()
            self.closing = False
            self.instance = secrets.token_hex(12)
            self.marker = self.home / "active.json"
            self.marker.write_text(
                json.dumps({"port": self.server_port, "instance": self.instance}),
                encoding="utf-8",
            )
        except BaseException:
            if hasattr(self, "socket"):
                super().server_close()
            self.session.close()
            raise

    def service_actions(self):
        if not self.closing and not self.desk.busy:
            try:
                self.desk.tick()
            except OSError:
                # Keep the UI reachable even on a full disk. No automatic resubmit.
                self.desk.state("无法保存任务，请检查剩余存储空间。")

    def server_close(self):
        if self.session.stream.closed:
            return
        self.closing = True
        super().server_close()
        if hasattr(self, "desk"):
            with self.desk.lock:
                self.desk.stop.set()
            if self.desk.worker:
                self.desk.worker.join()
            with self.io_lock:
                try:
                    self.marker.unlink(missing_ok=True)
                except OSError:
                    pass
        self.session.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "ClipDeck"
    sys_version = ""

    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(45)

    def validate(self):
        if self.headers.get_all("Host") != [self.server.origin[7:]]:
            return False
        origin = self.headers.get("Origin")
        if origin and origin != self.server.origin:
            return False
        if self.command == "POST" or self.path.startswith("/api/"):
            if self.command == "POST" and origin != self.server.origin:
                return False
            if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
                return False
            if not secrets.compare_digest(
                self.headers.get("X-ClipDeck", "").encode(), self.server.secret.encode()
            ):
                return False
        return True

    def headers_for(self, code, size, kind, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data: blob:; connect-src 'self'; media-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.headers_for(status, len(body), "application/json; charset=utf-8")
        self.wfile.write(body)

    def reject(self, status=403, reason="请求无法验证，请刷新本机工作台。"):
        self.close_connection = True
        self.send_json({"error": reason}, status)

    def serve_file(self, path):
        if not path.is_file() or path.suffix.lower() not in MIME:
            return self.reject(404, "未找到文件。")
        with path.open("rb") as stream:
            total = os.fstat(stream.fileno()).st_size
            start, end, status = 0, total - 1, 200
            extra = {"Accept-Ranges": "bytes"}
            spec = self.headers.get("Range")
            if spec:
                m = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", spec)
                if not m or not any(m.groups()):
                    return self.reject(416, "范围无效。")
                if m[1]:
                    start = int(m[1])
                if not m[1]:
                    start = max(0, total - int(m[2]))
                elif m[2]:
                    end = min(total - 1, int(m[2]))
                if not 0 <= start <= end < total:
                    return self.headers_for(
                        416, 0, "text/plain", {"Content-Range": f"bytes */{total}"}
                    )
                status = 206
                extra["Content-Range"] = f"bytes {start}-{end}/{total}"
            size = end - start + 1
            self.headers_for(status, size, MIME[path.suffix.lower()], extra)
            if self.command == "HEAD":
                return
            stream.seek(start)
            while size > 0:
                chunk = stream.read(min(size, 256 * 1024))
                if not chunk:
                    break
                self.wfile.write(chunk)
                size -= len(chunk)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            if not self.validate():
                return self.reject()
            path = urlsplit(self.path).path
            if path == "/health":
                return self.send_json(
                    {
                        "app": "ClipDeck",
                        "protocol": 1,
                        "version": settings.VERSION,
                        "instance": self.server.instance,
                    }
                )
            if path in ("/", "/index.html"):
                markup = (self.server.static / "index.html").read_text(encoding="utf-8")
                body = markup.replace(
                    "<!--LOCAL_ENGINE-->",
                    f'<meta name="local-session" content="{self.server.secret}"><meta name="local-media" content="{self.server.media_key}">',
                ).encode()
                self.headers_for(200, len(body), MIME[".html"])
                if self.command != "HEAD":
                    self.wfile.write(body)
                return
            if path == "/api/state":
                if not self.path.startswith("/api/"):
                    return self.reject()
                desk = self.server.desk
                v = self.headers.get("X-Clip-Version")
                with desk.lock:
                    data = desk.snapshot() if v != str(desk.sequence) else None
                return self.send_json({"state": data})
            m = re.fullmatch(r"/m/([a-f0-9]{32})/(thumb|video)/([a-f0-9]{32})", path)
            if m:
                if self.headers.get(
                    "Sec-Fetch-Site", "same-origin"
                ) != "same-origin" or not secrets.compare_digest(
                    m[1], self.server.media_key
                ):
                    return self.reject()
                desk = self.server.desk
                with desk.lock:
                    j = desk.get([m[3]])[0]
                    file = (
                        desk.thumbs / (j["hash"] + ".jpg")
                        if m[2] == "thumb"
                        else Path(j["path"])
                    )
                    if m[2] == "video" and (
                        file.suffix.lower() not in storage.TYPES or file.is_symlink()
                    ):
                        return self.reject()
                return self.serve_file(file)
            if re.fullmatch(
                r"/(?:assets/)?[A-Za-z0-9_-]+\.(?:js|css|svg|jpg|mp4|png|ico)", path
            ):
                return self.serve_file(self.server.static / path[1:])
            return self.reject(404, "此页面不存在。")
        except (FileNotFoundError, StudioError):
            return self.reject(404, "未找到文件。")
        except (BrokenPipeError, ConnectionResetError):
            return

    def do_POST(self):
        try:
            if (
                not self.path.startswith("/api/")
                or not self.validate()
                or self.server.closing
            ):
                return self.reject()
            require(
                not self.headers.get("Transfer-Encoding")
                and len(self.headers.get_all("Content-Length", [])) == 1,
                "请求内容无效。",
            )
            n = int(self.headers["Content-Length"])
            desk = self.server.desk
            if self.path == "/api/import":
                require(
                    self.headers.get_content_type() == "application/octet-stream",
                    "无法读取这条视频。",
                )
                with self.server.io_lock:
                    require(not self.server.closing, "服务正在退出。")
                    job_id = storage.stream_media(desk, self.rfile, n)
                return self.send_json({"id": job_id, "state": desk.snapshot()})
            require(
                self.headers.get_content_type() == "application/json"
                and 0 < n <= 8 * 1024 * 1024,
                "请求无效或任务过多。",
            )
            req = json.loads(self.rfile.read(n))
            require(isinstance(req, dict), "任务格式无效。")
            if self.path == "/api/preflight":
                return self.send_json(preflight(desk, req.get("ids")))
            require(
                self.path == "/api/action" and req.get("op") in ACTIONS,
                "不支持这项操作。",
            )
            with desk.lock:
                require(not self.server.closing, "服务正在退出。")
                if req["op"] not in ("stop", "focus"):
                    require(
                        req.get("revision") == desk.revision,
                        "其他窗口修改了任务。请刷新后再核对。",
                    )
                if req["op"] == "publish":
                    require(
                        settings.chrome_binary(),
                        "未检测到 Google Chrome。请先安装，再重新打开工作台。",
                    )
                desk.dispatch(req)
                state = desk.snapshot()
            self.send_json({"state": state})
        except StudioError as e:
            return self.reject(409, str(e))
        except (BrokenPipeError, ConnectionResetError):
            return
        except (ValueError, TypeError, KeyError, OverflowError):
            return self.reject(400, "任务数据有误，请重新选择。")
        except OSError:
            return self.reject(500, "无法读写本机文件，请检查权限和剩余空间。")


def running_origin(home):
    """Reopen only the already-running workspace that owns this data directory."""
    try:
        spec = json.loads((home / "active.json").read_text(encoding="utf-8"))
        port = spec["port"]
        if type(port) is not int or not 1 <= port <= 65535 or not spec.get("instance"):
            return ""
        conn = HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            conn.request("GET", "/health")
            res = conn.getresponse()
            if res.status == 200:
                value = json.loads(res.read(1024))
                if (
                    value.get("app") == "ClipDeck"
                    and value.get("instance") == spec["instance"]
                ):
                    return f"http://127.0.0.1:{port}/"
        finally:
            conn.close()
    except (ValueError, OSError, HTTPException, KeyError, TypeError, AttributeError):
        pass
    return ""


def self_test():
    """Exercise the bundled browser driver and local UI with temporary data only."""
    from playwright.sync_api import expect, sync_playwright

    if not settings.chrome_binary():
        print("未找到 Google Chrome，请安装后再试。")
        return 1
    with (
        tempfile.TemporaryDirectory(prefix="clipdeck-check-") as temp,
        WebServer(temp, 0) as server,
    ):
        worker = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        worker.start()
        try:
            with sync_playwright() as p:
                b = p.chromium.launch(
                    executable_path=settings.chrome_binary(), headless=True
                )
                page = b.new_page(service_workers="block")
                page.set_default_timeout(10000)
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(server.origin + "/")
                        else route.abort()
                    ),
                )
                page.goto(server.origin + "/")
                page.locator("#emptyDrop [data-act=demo]").click()
                expect(page.locator(".line")).to_have_count(3)
                page.locator("[data-act=review]").click()
                expect(page.locator(".review")).to_have_count(3)
                page.keyboard.press("Escape")
                page.locator("#demoStrip [data-act=exitDemo]").click()
                page.set_input_files("#files", str(ROOT / "assets" / "fields.mp4"))
                expect(page.locator(".line")).to_have_count(1, timeout=12000)
                expect(page.locator("[data-act=preview]").first).to_be_enabled()
                if (
                    len(server.desk.jobs) != 1
                    or server.desk.accounts
                    or server.desk.jobs[0]["status"] != "draft"
                ):
                    raise RuntimeError("任务检查失败")
                b.close()
        finally:
            server.shutdown()
            worker.join(3)
    print(
        "ClipDeck 自检通过 · 本地网页、Chrome 驱动、示例核对、视频导入。没有访问 TikTok。",
        flush=True,
    )
    return 0


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="ClipDeck · TikTok 本地发布工作台")
    parser.add_argument(
        "--version", action="version", version=f"ClipDeck {settings.VERSION}"
    )
    parser.add_argument(
        "--self-test", action="store_true", help="临时目录内离线检查 Chrome 和示例"
    )
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--home", type=Path, default=settings.default_home())
    opts = parser.parse_args()
    if not ROOT.joinpath("index.html").is_file():
        raise SystemExit("缺少网页资源，请解压完整的 ClipDeck 文件夹。")
    if opts.self_test:
        return self_test()
    if not 0 <= opts.port <= 65535:
        parser.error("端口超出范围。")
    try:
        server = WebServer(opts.home, opts.port)
    except (RuntimeError, OSError) as exc:
        if isinstance(exc, RuntimeError) and (url := running_origin(opts.home)):
            print(f"ClipDeck 已在运行 · {url}", flush=True)
            if not opts.no_open:
                webbrowser.open(url)
            return 0
        print(
            "无法启动。"
            + (str(exc) if isinstance(exc, RuntimeError) else "请检查端口和文件权限。"),
            flush=True,
        )
        return 1
    except (ValueError, TypeError, KeyError):
        print(
            "本机任务记录无法读取。请保留数据目录并检查 queue.json，未重置任务。",
            flush=True,
        )
        return 1
    print(
        f"ClipDeck {settings.VERSION} 已启动 · {server.origin}/\n仅限本机访问。发布期间请保持此窗口开启。按 Ctrl+C 退出。",
        flush=True,
    )

    def request_exit(signum, frame):
        # A shell can leave SIGINT ignored when the launcher ran in the background.
        # Let the main thread close the server and checkpoint any active job.
        if not server.closing:
            server.closing = True
            raise KeyboardInterrupt

    try:
        for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), request_exit)
        if not opts.no_open:
            t = threading.Timer(0.5, webbrowser.open, args=(server.origin + "/",))
            t.daemon = True
            t.start()
        server.serve_forever(0.25)
    except KeyboardInterrupt:
        print("正在安全停止，已点击发布的任务将保留核对记录。", flush=True)
    finally:
        server.closing = True
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
