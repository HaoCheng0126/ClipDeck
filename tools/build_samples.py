"""Optional source to reproduce the bundled silent animation examples."""

import base64
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

here = Path(__file__).resolve().parent
assets = here.parent / "web/assets"
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome", headless=True)
    page = b.new_page()
    page.add_script_tag(content=(here / "illustrations.js").read_text())
    for idx, name in enumerate(["fields", "sea", "train"]):
        proc = subprocess.Popen(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "image2pipe",
                "-framerate",
                "24",
                "-i",
                "-",
                "-c:v",
                "libx264",
                "-crf",
                "19",
                "-preset",
                "fast",
                "-an",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(assets / f"{name}.mp4"),
            ],
            stdin=subprocess.PIPE,
        )
        for f in range((6 + idx) * 24):
            frame = base64.b64decode(page.evaluate("p=>draw(...p)", [idx, f / 24]))
            if f == 48:
                (assets / f"{name}.jpg").write_bytes(frame)
            proc.stdin.write(frame)
        proc.stdin.close()
        assert proc.wait() == 0
    b.close()
