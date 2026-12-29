import os
import shutil
import sys
from pathlib import Path

VERSION = "1.1.0"


def chrome_binary():
    # Never borrow the interactive user's default Chrome data directory.
    if sys.platform == "darwin":
        paths = [
            d / "Google Chrome.app/Contents/MacOS/Google Chrome"
            for d in (Path("/Applications"), Path.home() / "Applications")
        ]
    elif sys.platform == "win32":
        paths = [
            Path(os.environ[v]) / "Google/Chrome/Application/chrome.exe"
            for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
            if v in os.environ
        ]
    else:
        paths = [
            Path(v)
            for v in map(shutil.which, ("google-chrome", "google-chrome-stable"))
            if v
        ]
    return next((str(p) for p in paths if p.is_file()), None)


def default_home():
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/ClipDeck"
    if sys.platform == "win32":
        return (
            Path(os.getenv("LOCALAPPDATA", str(Path.home() / "AppData/Local")))
            / "ClipDeck"
        )
    return (
        Path(os.getenv("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "ClipDeck"
    )


class Session:
    def __init__(self, home):
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.stream = (home / "session.lock").open("a+b")
        try:
            if sys.platform == "win32":
                import msvcrt

                self.stream.seek(0)
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.stream.close()
            raise RuntimeError(
                "ClipDeck 正在使用这组任务。请先退出旧版 Mac 应用，或返回已打开的本机工作台。"
            ) from None

    def close(self):
        self.stream.close()
