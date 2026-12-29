import json
import os
import shutil
import time

from fastapi import Request
from fastapi.responses import FileResponse

from services.common.artifact import checked
from services.common.db import Error, dump, now, sha, uid

from .layouts import compose
from .main import Revision


def refs(node):
    if node["type"] == "Image":
        yield node["props"]["asset_id"]
    for c in node["children"]:
        yield from refs(c)


def freeze(t, rev):
    site = t.site(rev)
    pages = []
    ids = set()
    for page in t.pages():
        doc = compose(t, t.page(page["page_id"])["document"])
        pages.append({"name": page["name"], "route": page["route"], "document": doc})
        pages[-1]["description"] = page["seo"]
    from .content import expand

    expand(t, pages)
    for p in pages:
        ids.update(refs(p["document"]["root"]))
    if not pages:
        raise Error(422, "EMPTY", "请先创建页面")
    assets = [
        {k: a[k] for k in ("asset_id", "sha256", "mime_type")}
        for a in t.assets()
        if a["asset_id"] in ids
    ]
    if len(ids) != len(assets):
        raise Error(422, "MISSING_ASSET", "图片不存在")
    snapshot = {
        "title": site["title"],
        "pages": pages,
        "assets": assets,
        "site_revision": rev,
        "public_base_url": os.getenv("PUBLIC_BASE_URL", "").rstrip("/"),
    }
    return queue(t, snapshot)


def queue(t, snapshot):
    rev = snapshot["site_revision"]
    assets = snapshot["assets"]
    value = dump(snapshot)
    if len(value.encode()) > 16 * 1024**2:
        raise Error(413, "SNAPSHOT_LIMIT", "站点超过 16 MiB")
    sid = uid()
    t.insert(
        "build_snapshots",
        snapshot_id=sid,
        site_revision=rev,
        payload=value,
        payload_hash=sha(value),
        created_at=now(),
        renderer_version="1.1.0" if "knowledge" in snapshot else "1.0.0",
    )
    for a in assets:
        t.insert(
            "snapshot_assets",
            snapshot_id=sid,
            asset_id=a["asset_id"],
            sha256=a["sha256"],
        )
    job = {
        "build_id": uid(),
        "snapshot_id": sid,
        "site_revision": rev,
        "status": "queued",
    }
    t.insert("build_jobs", **job, phase="queued", created_at=now())
    return job


def install(app, repo, mutate):
    @app.get("/api/diagnostics")
    def diagnostics():
        free = shutil.disk_usage(repo.root).free
        with repo.tx() as t:
            h = t.one("SELECT * FROM health")
            last = t.one(
                "SELECT value FROM site_settings WHERE name='backup'", required=False
            )
            return dict(
                h,
                disk_free=free,
                last_backup=last["value"] if last else None,
                stalled=t.one(
                    "SELECT count(*) n FROM build_jobs WHERE status='running' AND heartbeat<?",
                    time.time() - 60,
                )["n"],
                worker_alive=time.time() - h["heartbeat"] < 15,
                queued=t.one("SELECT count(*) n FROM build_jobs WHERE status='queued'")[
                    "n"
                ],
            )

    @app.post("/api/builds", status_code=202)
    def build(body: Revision, r: Request):
        return mutate(
            r, body.model_dump(), lambda t: freeze(t, body.expected_site_revision)
        )

    @app.get("/api/builds/{bid}")
    def job(bid: str):
        with repo.tx() as t:
            row = t.one("SELECT * FROM build_jobs WHERE build_id=?", bid)
            if row["manifest"]:
                row["manifest"] = json.loads(row["manifest"])
            return row

    @app.get("/api/previews/{bid}/{path:path}")
    def preview(r: Request, bid: str, path: str):
        if b"%" in r.scope["raw_path"] or ".." in path or "\\" in path:
            raise Error(404, "PATH", "非法预览路径")
        row = job(bid)
        if row["status"] != "succeeded":
            raise Error(404, "BUILD", "构建不可用")
        if not path or path.endswith("/"):
            path += "index.html"
        f = next((x for x in row["manifest"]["files"] if x["path"] == path), None)
        if not f:
            raise Error(404, "PATH", "未列入清单")
        try:
            file = checked(repo.root / "builds" / bid / "dist", f)
        except ValueError:
            raise Error(410, "GONE", "预览已失效") from None
        return FileResponse(
            file,
            media_type=f["mime"],
            headers={
                "Content-Security-Policy": "sandbox; default-src 'none'; script-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
                "Referrer-Policy": "no-referrer",
            },
        )
