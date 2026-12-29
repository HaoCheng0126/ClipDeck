"""Build portable, per-OS ZIPs from source only. No account data or signing identity."""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
WIN_ARTIFACTS = {
    "python-3.14.11-embed-amd64.zip": (
        "https://www.python.org/ftp/python/3.14.11/",
        "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964",
    ),
    "playwright-1.66.1-py3-none-win_amd64.whl": (
        "https://files.pythonhosted.org/packages/87/ce/8e0ad92509795caa7114e1111afeb4b50ed78d3fbf7481b83c38044663a3/",
        "da81808829484d9986f571d8cf85781d12e9d747e44a77c2bc2abd5ae13e31db",
    ),
    "greenlet-3.5.6-cp314-cp314-win_amd64.whl": (
        "https://files.pythonhosted.org/packages/c9/9e/019642432e6ae283301df1361227d47610709d2dc69a38f95edef266d713/",
        "f8f0bd690e1a41294ac87905e8121c81a3761ec2583c768f13467428606c8c7a",
    ),
}


def copy(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    dest.chmod(0o755 if src.suffix == ".command" else 0o644)


def common(build):
    for name in ("使用说明.txt", "THIRD_PARTY.md"):
        copy(ROOT / name, build / name)
    notices = build / "licenses"
    folder = ROOT / "core" / "vendor"
    for source in [
        folder / "tiktok-uploader.LICENSE",
        *sorted((folder / "notices").glob("*.txt")),
    ]:
        copy(source, notices / source.name)


def windows(build, cache):
    runtime = build / "runtime"
    cache.mkdir(exist_ok=True, parents=True)
    for name, (url, expected) in WIN_ARTIFACTS.items():
        archive = cache / name
        if not archive.exists():
            subprocess.run(
                [
                    "curl",
                    "-fLS",
                    "--retry",
                    "3",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    url + name,
                    "-o",
                    str(archive),
                ],
                check=True,
            )
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Unexpected SHA-256 for " + name)
        dest = runtime if name.endswith(".zip") else runtime / "Lib" / "site-packages"
        with ZipFile(archive) as z:
            for item in z.namelist():
                if not (dest / item).resolve().is_relative_to(dest.resolve()):
                    raise ValueError("Invalid archive path")
            z.extractall(dest)
    # An embedded interpreter ignores PYTHONPATH. Keep imports inside this package.
    (runtime / "python314._pth").write_text(
        "python314.zip\n.\nLib/site-packages\n../core\n",
        encoding="ascii",
        newline="\r\n",
    )
    for name in [
        "core/browser.py",
        "core/studio_prompts.py",
        "core/queue_store.py",
        "core/planner.py",
        "core/receipts.py",
        "core/server.py",
        "core/settings.py",
        "core/storage.py",
        "core/vendor/__init__.py",
        "core/vendor/studio_form.py",
        "core/vendor/selectors.toml",
        "Start ClipDeck.cmd",
    ]:
        copy(ROOT / name, build / name)
    copy_web(build / "web")
    for file in [
        "python.exe",
        "python314.dll",
        "python314.zip",
        "Lib/site-packages/greenlet/_greenlet.cp314-win_amd64.pyd",
        "Lib/site-packages/playwright/driver/node.exe",
        "Lib/site-packages/playwright/driver/package/cli.js",
    ]:
        if not (runtime / file).is_file():
            raise FileNotFoundError(file)
    for item in (build / "core").rglob("*.py"):
        compile(item.read_bytes(), item.name, "exec")


def copy_web(dest):
    for name in [
        "index.html",
        "app.js",
        "demo.js",
        "plans.js",
        "app.css",
        "assets/logo.svg",
        *(
            f"assets/{stem}.{ext}"
            for stem in ("sea", "fields", "train")
            for ext in ("jpg", "mp4")
        ),
    ]:
        copy(ROOT / "web" / name, dest / name)


def macos(build, work):
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise SystemExit("Build the Mac package on Apple Silicon.")
    copy_web(work / "web")
    env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work / "pyinstaller-cache"))
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "PyInstaller",
            "--clean",
            "--noconfirm",
            "--onedir",
            "--name",
            "ClipDeck",
            "--log-level",
            "WARN",
            "--specpath",
            str(work),
            "--distpath",
            str(work / "dist"),
            "--workpath",
            str(work / "build"),
            "--target-arch",
            "arm64",
            "--add-data",
            str(ROOT / "core/vendor/selectors.toml") + ":vendor",
            "--add-data",
            str(work / "web") + ":web",
            "--paths",
            str(ROOT / "core"),
            str(ROOT / "core/server.py"),
        ],
        env=env,
        cwd=work,
        check=True,
    )
    (work / "dist" / "ClipDeck").rename(build / "runtime")
    copy(ROOT / "Start ClipDeck.command", build / "Start ClipDeck.command")
    subprocess.run([str(build / "Start ClipDeck.command"), "--self-test"], check=True)


def package(build, out):
    with ZipFile(out, "w", ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(build.rglob("*")):
            rel = p.relative_to(build.parent).as_posix()
            if p.name in {
                "active.json",
                "session.lock",
                "queue.json",
                "Profiles",
                "WebMedia",
                "Previews",
                ".DS_Store",
                ".env",
                ".git",
            } or p.suffix in (".log", ".pem"):
                raise ValueError("Non-release file: " + p.name)
            if p.is_symlink():
                target = os.readlink(p)
                if os.path.isabs(target) or not p.resolve().is_relative_to(build):
                    raise ValueError("Uncontained symlink")
                info = ZipInfo(rel)
                info.create_system = 3
                info.external_attr = 0o120777 << 16
                z.writestr(info, target)
            elif p.is_file():
                z.write(p, rel)
    with ZipFile(out) as z:
        if z.testzip() is not None:
            raise RuntimeError("Archive integrity error")
    with out.open("rb") as stream:
        print(
            hashlib.file_digest(stream, "sha256").hexdigest(),
            " ",
            out.name,
            sep="",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("platform", choices=("macos-arm64", "windows-x64"))
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--cache", type=Path, default=ROOT / "build" / "wheels")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.resolve()) as folder:
        work = Path(folder)
        build = work / "ClipDeck"
        build.mkdir()
        common(build)
        if args.platform == "macos-arm64":
            macos(build, work)
        else:
            windows(build, args.cache.resolve())
        package(build, args.out / f"ClipDeck-{args.platform}.zip")


if __name__ == "__main__":
    main()
