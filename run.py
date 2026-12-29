"""Source checkout launcher. The release archives ship their own runtime."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQ = ROOT / "requirements.txt"


def main():
    if sys.version_info < (3, 11):  # noqa: UP036 - launcher may be run with an older system Python
        print("需要 Python 3.11 或更新版本。也可以下载自带运行环境的 ClipDeck 压缩包。")
        return 1
    venv = ROOT / f".venv-clipdeck-{sys.version_info.major}{sys.version_info.minor}"
    interpreter = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    marker = venv / ".clipdeck-ready"
    requirements = REQ.read_bytes()
    try:
        if not interpreter.is_file():
            print("首次启动，正在准备独立运行环境…", flush=True)
            subprocess.run(
                [sys.executable, "-I", "-B", "-m", "venv", str(venv)], check=True
            )
        if not marker.is_file() or marker.read_bytes() != requirements:
            print("正在下载并核验浏览器驱动，首次启动需要联网。", flush=True)
            subprocess.run(
                [
                    str(interpreter),
                    "-I",
                    "-B",
                    "-m",
                    "pip",
                    "--disable-pip-version-check",
                    "install",
                    "--only-binary=:all:",
                    "--require-hashes",
                    "-r",
                    str(REQ),
                ],
                check=True,
            )
            marker.write_bytes(requirements)
    except (OSError, subprocess.CalledProcessError):
        print(
            "准备失败。请检查网络、目录权限和 Python 的 venv 组件，或改用 GitHub Releases 提供的完整压缩包。"
        )
        return 1
    args = [
        str(interpreter),
        "-X",
        "utf8",
        "-B",
        "-u",
        str(ROOT / "core" / "server.py"),
        *sys.argv[1:],
    ]
    if os.name != "nt":
        os.execv(str(interpreter), args)
    try:
        return subprocess.call(args, cwd=ROOT)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
