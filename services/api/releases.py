import os
import time
from typing import Literal

from fastapi import Request
from fastapi.responses import FileResponse
from pydantic import Field

from services.common.db import Error, now, sha, uid

from .main import Model


class Confirm(Model):
    confirm: Literal[True]
    expected_current: str | None


class Publish(Confirm):
    build_id: str
    manifest_hash: str
    version: str = Field(
        default="",
        max_length=48,
        pattern=r"^([Vv]?[0-9]+[.][0-9]+[.][0-9]+([-+][A-Za-z0-9.-]+)?)?$",
    )
    notes: str = Field(default="", max_length=1000)


class Empty(Model):
    pass


def install(app, repo, mutate):
    def queue(r, body, kind, rid=None):
        def create(t):
            bid = None
            expected = None
            target = rid
            if kind != "export":
                expected = body.expected_current
                if t.site()["current"] != expected:
                    raise Error(409, "CURRENT_CHANGED", "线上版本已变化，请核对")
                if t.one("SELECT problem FROM health")["problem"]:
                    raise Error(409, "REVIEW", "请先检查线上指针")
            if kind == "publish":
                bid = body.build_id
                build = t.one(
                    "SELECT * FROM build_jobs WHERE build_id=? AND status='succeeded'",
                    bid,
                )
                if (
                    build["manifest_hash"] != body.manifest_hash
                    or sha(build["manifest"]) != body.manifest_hash
                ):
                    raise Error(409, "MANIFEST", "构建摘要不符")
                target = "release-" + bid
            else:
                t.one(
                    "SELECT release_id FROM releases WHERE release_id=? AND published_at IS NOT NULL",
                    rid,
                )
            if kind == "delete" and (
                target == expected
                or target in os.getenv("PINNED_RELEASES", "").split(",")
            ):
                raise Error(409, "PROTECTED", "不能删除线上或固定版本")
            if t.one(
                """SELECT 1 FROM operations WHERE target_id=? AND status IN ('queued','running','needs_review')
                AND (kind='delete' OR ?='delete')""",
                target,
                kind,
                required=False,
            ):
                raise Error(409, "BUSY", "版本操作尚未结束")
            op = uid()
            t.insert(
                "operations",
                operation_id=op,
                kind=kind,
                version=body.version if kind == "publish" else "",
                notes=body.notes.strip() if kind == "publish" else "",
                actor=r.state.actor,
                build_id=bid,
                target_id=target,
                expected_current=expected,
                status="queued",
                phase="queued",
                created_at=now(),
            )
            return {"operation_id": op, "status": "queued"}

        return mutate(r, body.model_dump(), create)

    @app.post("/api/releases", status_code=202)
    def publish(r: Request, body: Publish):
        return queue(r, body, "publish")

    @app.post("/api/releases/{rid}/rollback", status_code=202)
    def rollback(rid: str, r: Request, body: Confirm):
        return queue(r, body, "rollback", rid)

    @app.post("/api/releases/{rid}/exports", status_code=202)
    def export(rid: str, r: Request, body: Empty):
        return queue(r, body, "export", rid)

    @app.post("/api/releases/{rid}/delete", status_code=202)
    def delete_version(rid: str, r: Request, body: Confirm):
        return queue(r, body, "delete", rid)

    @app.get("/api/releases")
    def versions():
        with repo.tx() as t:
            return {
                "current": t.site()["current"],
                "items": t.rows(
                    "SELECT version,notes,release_id,site_revision,manifest_hash,published_at FROM releases WHERE published_at IS NOT NULL ORDER BY published_at DESC"
                ),
            }

    @app.get("/api/operations/{oid}")
    def operation(oid: str):
        with repo.tx() as t:
            return t.one("SELECT * FROM operations WHERE operation_id=?", oid)

    @app.get("/api/exports/{oid}/download")
    def download(oid: str):
        with repo.tx() as t:
            row = t.one("SELECT * FROM exports WHERE operation_id=?", oid)
        path = repo.root / "exports" / (oid + ".zip")
        if time.time() > row["expires"] or not path.is_file():
            raise Error(410, "EXPIRED", "请重新导出")
        return FileResponse(
            path,
            media_type="application/zip",
            filename=row["release_id"] + ".zip",
            headers={"X-SHA256": row["sha256"]},
        )
