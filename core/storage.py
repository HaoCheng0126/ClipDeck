"""Stream user-selected File objects to local, per-task storage. No path API."""

import base64
import binascii
import hashlib
import json
import os
import re
import shutil
import struct
import unicodedata
from pathlib import Path

from queue_store import EDITABLE, TYPES, remember, require, uid

MAX_FILE = 4 * 1024**3
MAX_META = 400 * 1024
RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.IGNORECASE)


def read_metadata(stream, length):
    require(4 < length <= MAX_FILE + MAX_META + 4, "文件过大或为空，单条最多 4 GB。")
    head = stream.read(4)
    require(len(head) == 4, "未收到文件。")
    n = struct.unpack(">I", head)[0]
    require(2 <= n <= MAX_META and 0 < length - n - 4 <= MAX_FILE, "视频信息不完整。")
    spec = json.loads(stream.read(n))
    require(
        isinstance(spec, dict) and isinstance(spec.get("name"), str), "请重新选择视频。"
    )
    name = unicodedata.normalize("NFC", spec["name"])
    require(
        not re.search(r'[<>:"/\\|?*\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', name)
        and not RESERVED.match(name)
        and not name.startswith(".")
        and len(name.encode()) < 240
        and Path(name).suffix.lower() in TYPES,
        "文件名或格式不支持，请用简短的 MP4、MOV、M4V 或 WebM 文件名。",
    )
    info = {"name": name, "size": length - n - 4}
    for field, limit in [("width", 65536), ("height", 65536), ("duration", 86400)]:
        number = spec.get(field, 0)
        require(
            type(number) is int and 0 < number <= limit,
            "视频无法播放或没有有效的视频轨道，请尝试 H.264 编码的 MP4。",
        )
        info[field] = number
    try:
        image = base64.b64decode(spec.get("jpg", ""), validate=True)
    except (ValueError, TypeError, binascii.Error):
        image = b""
    require(
        not image or (image.startswith(b"\xff\xd8") and image.endswith(b"\xff\xd9")),
        "缩略图格式不正确。",
    )
    return info, image, spec.get("relink")


def stream_media(desk, stream, length):
    info, thumb, relink = read_metadata(stream, length)
    require(
        shutil.disk_usage(desk.media).free > info["size"] + 64 * 1024**2,
        "这台电脑可用空间不足，请释放空间后再试。",
    )
    token = uid()
    folder = desk.media / token
    folder.mkdir(mode=0o700)
    keep = False
    try:
        path = folder / info["name"]
        sha = hashlib.sha256()
        remaining = info["size"]
        with path.open("xb") as out:
            while remaining:
                chunk = stream.read(min(1024 * 1024, remaining))
                require(chunk, "读取被中断，请重新选择这条视频。")
                if remaining == info["size"]:
                    webm = path.suffix.lower() == ".webm"
                    require(
                        (webm and chunk[:4] == b"\x1aE\xdf\xa3")
                        or (
                            not webm
                            and chunk[4:8]
                            in (b"ftyp", b"free", b"wide", b"mdat", b"moov", b"skip")
                        ),
                        "视频内容与文件格式不符，请选择原视频。",
                    )
                sha.update(chunk)
                out.write(chunk)
                remaining -= len(chunk)
            out.flush()
            os.fsync(out.fileno())
        digest = sha.hexdigest()
        with desk.lock:
            require(not desk.busy, "已有其他操作，请完成后重新选择该视频。")
            if relink:
                item = desk.get([relink])[0]
                require(
                    item["status"] in EDITABLE and not Path(item["path"]).is_file(),
                    "只能重新定位找不到原文件的任务。",
                )
                require(
                    item["hash"] == digest,
                    "内容和原视频不同，原任务未更改。请选择同一个视频。",
                )
            else:
                require(
                    not any(
                        j["hash"] == digest and j["status"] in EDITABLE
                        for j in desk.jobs
                    ),
                    "队列中已有相同视频。",
                )
                item = {
                    "id": token,
                    "caption": path.stem[:2200],
                    "account": "",
                    "visibility": "",
                    "note": "",
                    "time": "",
                    "handle": "",
                    "status": "draft",
                }
            if thumb:
                (desk.thumbs / (digest + ".jpg")).write_bytes(thumb)
            previous = dict(item)
            if relink:
                remember(item)
                item.update(status="draft", handle="", note="已重新定位相同视频。")
            else:
                desk.jobs.append(item)
            item.update(
                info, hash=digest, path=str(path), managed=True, storageKey=token
            )
            try:
                desk.persist()
            except OSError:
                if not relink:
                    desk.jobs.remove(item)
                else:
                    item.clear()
                    item.update(previous)
                raise
            keep = True
            desk.state()
            return item["id"]
    finally:
        if not keep:
            shutil.rmtree(folder, ignore_errors=True)


def sweep(desk):
    """Discard partial imports or stale disposable copies left by a crashed worker."""
    active = {
        Path(j["path"]).parent
        for j in desk.jobs
        if j.get("managed") and j["status"] != "submitted"
    }
    for folder in desk.media.iterdir():
        if (
            folder not in active
            and not folder.is_symlink()
            and folder.is_dir()
            and re.fullmatch(r"[0-9a-f]{32}", folder.name)
        ):
            shutil.rmtree(folder, ignore_errors=True)
