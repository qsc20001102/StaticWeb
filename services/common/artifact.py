import json
import re

from .db import sha


def checked(base, entry):
    name = entry["path"]
    if not re.fullmatch(
        r"(?:(?:[a-z0-9_-]+/)*index\.html|404\.html|robots\.txt|sitemap\.xml|assets/(?:css/site\.[a-f0-9]{64}\.css|js/reader\.[a-f0-9]{64}\.js|files/[a-f0-9]{64}\.(?:txt|pdf)|images/[a-f0-9]{64}\.(?:jpg|png|webp)))",
        name,
    ):
        raise ValueError("非法产物路径")
    path = base / name
    if (
        base.is_symlink()
        or path.resolve() != base.resolve() / name
        or not path.is_file()
        or path.is_symlink()
    ):
        raise ValueError("文件缺失或含链接")
    if (
        path.stat().st_size != entry["bytes"]
        or entry["bytes"] > 64 * 1024**2
        or sha(path.read_bytes()) != entry["sha256"]
    ):
        raise ValueError("文件校验失败")
    return path


def verify(base, manifest):
    names = set()
    for item in manifest["files"]:
        checked(base, item)
        names.add(item["path"])
    actual = set()
    for f in base.rglob("*"):
        if f.is_symlink():
            raise ValueError("含链接")
        if f.is_file():
            actual.add(f.relative_to(base).as_posix())
    if (
        len(names) != len(manifest["files"])
        or names != actual
        or not {"index.html", "404.html", "robots.txt"} <= names
    ):
        raise ValueError("清单不一致")


def check_output(stdout, work):
    if len(stdout.splitlines()) != 1:
        raise ValueError("协议行数错误")
    out = json.loads(stdout)
    if (
        out.get("protocol_version") != 1
        or not isinstance(out.get("files"), list)
        or any(".." in s or s.startswith("/") for s in out["files"])
    ):
        raise ValueError("协议错误")
    path = work / "manifest.json"
    if not path.is_file() or path.is_symlink():
        raise ValueError("缺少清单")
    raw = path.read_text(encoding="utf8")
    manifest = json.loads(raw)
    if (
        manifest["schema_version"] != 1
        or [f["path"] for f in manifest["files"]] != out["files"]
    ):
        raise ValueError("清单格式错误")
    verify(work / "dist", manifest)
    return raw
