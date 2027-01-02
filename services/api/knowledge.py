import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from fastapi import Form, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import Field

from services.common.db import Error, dump, now, uid
from services.common.media import normalize, store

from .builds import queue
from .main import Model, Name, Revision


class Link(Model):
    title: Name
    url: str = Field(max_length=1024)


class Menu(Link):
    children: list[Link] = Field(max_length=40)


class Settings(Revision):
    tone: Literal["free", "light", "dark"] = "free"
    icon_shape: Literal["square", "rounded", "circle"] = "square"
    article_base_url: str = Field(default="", max_length=1024)
    title: Name
    description: str = Field(max_length=500)
    icp: str = Field(max_length=120)
    icon: str | None
    menu: list[Menu] = Field(max_length=40)


class Term(Revision):
    kind: Literal["category", "tag"]
    name: str = Field(min_length=1, max_length=40)


class AttachmentBatch(Revision):
    asset_ids: list[str] = Field(min_length=1)


def selected_files(t, eid, body):
    article(t, eid, body.expected_site_revision)
    ids = set(body.asset_ids)
    if len(ids) != len(body.asset_ids):
        raise Error(422, "DUPLICATE", "不能重复选择同一附件")
    files = t.rows(
        """SELECT asset_id, filename, sha256, bytes FROM article_files
           JOIN assets USING(asset_id) WHERE entry_id=? AND deleted_at IS NULL
           ORDER BY filename""",
        eid,
    )
    selected = [f for f in files if f["asset_id"] in ids]
    if len(selected) != len(ids):
        raise Error(404, "FILE", "部分附件不存在，请刷新后重试")
    return selected


def detach_file(t, eid, aid):
    if not t.execute(
        "DELETE FROM article_files WHERE entry_id=? AND asset_id=?", eid, aid
    ).rowcount:
        raise Error(404, "FILE", "附件不存在")
    t.update("assets", "asset_id=?", aid, deleted_at=now())


class ZipBuffer:
    """Non-seekable sink so zipfile can send each chunk without staging the archive."""

    def __init__(self):
        self.data = bytearray()

    def write(self, chunk):
        self.data.extend(chunk)
        return len(chunk)

    def flush(self):
        pass

    def drain(self):
        data = bytes(self.data)
        self.data.clear()
        return data


def attachment_zip(media, files):
    buf = ZipBuffer()
    with ZipFile(buf, "w") as archive:
        for f in files:
            with (
                (media / f["sha256"]).open("rb") as src,
                archive.open(
                    f["filename"], "w", force_zip64=f["bytes"] >= 2**31
                ) as dest,
            ):
                while chunk := src.read(256 * 1024):
                    dest.write(chunk)
                    yield buf.drain()
    yield buf.drain()


def terms(t):
    return t.rows("SELECT * FROM terms ORDER BY id")


def term_routes(t):
    return {f"/{x['kind']}/{x['id']}/": x for x in terms(t)}


class Metadata(Revision):
    pinned: bool | None = None
    hidden: bool | None = None
    published_at: str | None = Field(default=None, max_length=48)
    status: Literal["published", "draft"]
    category: str = Field(max_length=40)
    tags: list[str] = Field(max_length=20)


def settings(t):
    row = t.one(
        "SELECT value FROM site_settings WHERE name='knowledge'", required=False
    )
    return (
        json.loads(row["value"])
        if row
        else {
            "tone": "free",
            "icon_shape": "square",
            "article_base_url": "",
            "description": "",
            "icp": "",
            "icon": None,
            "menu": [{"title": "首页", "url": "/", "children": []}],
        }
    )


def articles(t, live=False):
    files = {}
    attached = t.rows("""SELECT entry_id,filename,asset_id,bytes,mime_type FROM article_files
        JOIN assets USING(asset_id) WHERE deleted_at IS NULL ORDER BY filename""")
    for item in attached:
        files.setdefault(item.pop("entry_id"), []).append(item)
    query = """SELECT entry_id,title,slug,source_name,category,tags,status,published_at,pinned,hidden,manual_date,summary,cover"""
    if live:
        query += ",body"
    query += " FROM content_entries WHERE collection='articles'"
    args = []
    if live:
        query += " AND status='published' AND published_at<=?"
        args.append(now())
    result = t.rows(query + " ORDER BY pinned DESC,published_at DESC,entry_id", *args)
    for a in result:
        if a["source_name"] and live:
            content = without_front_matter(a["body"])
            if content != a["body"]:
                a["body"] = content
                a["summary"] = excerpt(content)
        a["pinned"] = bool(a["pinned"])
        a["hidden"] = bool(a["hidden"])
        a["manual_date"] = bool(a["manual_date"])
        if a["status"] == "draft" and not a["manual_date"]:
            a["published_at"] = None
        a["tags"] = json.loads(a["tags"])
        a["files"] = files.get(a["entry_id"], [])
    return result


def article(t, eid, revision):
    t.site(revision)
    return t.one(
        "SELECT * FROM content_entries WHERE entry_id=? AND collection='articles'", eid
    )


def check_name(file):
    name = file.filename or ""
    if (
        not name.strip()
        or len(name) > 200
        or ".." in name
        or re.search(r'[\\/:*?"<>|\x00-\x1f]', name)
    ):
        raise Error(422, "NAME", "文件名无效，请移除路径与特殊字符")
    return name


def markdown(file):
    name = check_name(file)
    if not name.lower().endswith(".md") or file.content_type not in (
        "text/markdown",
        "text/plain",
        "text/x-markdown",
        "application/octet-stream",
    ):
        raise Error(422, "MARKDOWN", "只支持 UTF-8 编码的 .md 文件")
    raw = file.file.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise Error(413, "SIZE", "文章不能超过 1 MiB")
    try:
        body = raw.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise Error(422, "UTF8", "请使用 UTF-8 编码") from None
    if not body.strip() or "\0" in body:
        raise Error(422, "EMPTY", "文章为空或包含二进制内容")
    content = without_front_matter(body)
    heading = re.match(r"^\s*#\s+([^\n]+)", content)
    title = (heading[1].strip() if heading else Path(name).stem)[:120]
    return {
        "title": title,
        "body": body,
        "source_name": name,
        "summary": excerpt(content),
    }


def without_front_matter(body):
    # Ignore only a delimited metadata header, leaving ordinary horizontal rules alone.
    if not body.startswith("---\n"):
        return body
    end = re.search(r"^---[ \t]*(?:\n|$)", body[4:], re.MULTILINE)
    if not end or not re.match(
        r"^(?:[ \t]*\n)*[A-Za-z_][\w.-]*:[ \t]", body[4 : 4 + end.start()]
    ):
        return body
    return body[4 + end.end() :]


def excerpt(body):
    summary = next(
        (
            s.strip()
            for s in body.splitlines()
            if s.strip()
            and not s.lstrip().startswith(("#", "!", "[", "```", "---", "<"))
        ),
        "",
    )
    return summary[:130]


def snapshot(t, rev):
    site = t.site(rev)
    info = settings(t)
    info.pop("article_base_url", None)
    items = articles(t, True)
    ids = {info["icon"]} if info["icon"] else set()
    pages = [{"route": "/", "name": "", "description": info["description"]}]
    for a in items:
        if a["cover"]:
            ids.add(a["cover"])
        ids.update(f["asset_id"] for f in a["files"])
        pages.append(
            {
                "route": "/articles/" + a["slug"] + "/",
                "name": a["title"],
                "description": a["summary"],
                "hidden": a["hidden"],
            }
        )
    routes = {p["route"] for p in pages}
    available = term_routes(t)
    listings = {}
    hidden = {"/articles/" + a["slug"] for a in items if a["hidden"]}

    def listed(link):
        path = (
            unquote(urlsplit(link["url"]).path).removesuffix("index.html").rstrip("/")
        )
        return path not in hidden

    menu = []
    for main in info["menu"]:
        children = [child for child in main["children"] if listed(child)]
        if not listed(main):
            menu.extend({**child, "children": []} for child in children)
        elif main["url"] or children:
            menu.append({**main, "children": children})
    info["menu"] = menu
    for main in info["menu"]:
        for link in [main, *main["children"]]:
            url = link["url"]
            if url in available and url not in routes:
                term = available[url]
                listings[url] = term
                routes.add(url)
                pages.append(
                    {
                        "route": url,
                        "name": term["name"],
                        "description": info["description"],
                    }
                )
            if url.startswith("/") and url not in routes:
                raise Error(422, "MENU", "菜单目标未加入发布：" + link["title"])
    assets = [
        {k: a[k] for k in ("asset_id", "sha256", "mime_type")}
        for a in t.assets(include_files=True)
        if a["asset_id"] in ids
    ]
    if len(ids) != len(assets):
        raise Error(422, "MISSING_ASSET", "文章附件或站点图标已失效")
    return queue(
        t,
        {
            "title": site["title"],
            "site_revision": rev,
            "knowledge": dict(**info, articles=items, listings=listings),
            "pages": pages,
            "assets": assets,
            "public_base_url": os.getenv("PUBLIC_BASE_URL", "").rstrip("/"),
        },
    )


def install(app, repo, mutate):
    @app.get("/api/knowledge")
    def read():
        with repo.tx() as t:
            return dict(
                **t.site(),
                **settings(t),
                articles=articles(t),
                terms=terms(t),
                public_base_url=os.getenv("PUBLIC_BASE_URL", "").rstrip("/"),
                site_port=os.getenv("SITE_PORT", "18081"),
            )

    @app.get("/api/knowledge/articles/{eid}/source")
    def source(eid: str):
        with repo.tx() as t:
            return t.one(
                "SELECT body FROM content_entries WHERE entry_id=? AND collection='articles'",
                eid,
            )

    @app.post("/api/knowledge/terms", status_code=201)
    def add_term(body: Term, r: Request):
        def put(t):
            t.site(body.expected_site_revision)
            name = body.name.strip()
            if not name or re.search(r"[\x00-\x1f]", name):
                raise Error(422, "TERM", "名称不能为空或含控制字符")
            if t.one(
                "SELECT id FROM terms WHERE kind=? AND name=?",
                body.kind,
                name,
                required=False,
            ):
                raise Error(409, "TERM", "名称已存在")
            t.insert("terms", kind=body.kind, name=name)
            return {"site_revision": t.bump()}

        return mutate(r, body.model_dump(), put)

    @app.delete("/api/knowledge/terms/{tid}")
    def remove_term(tid: int, expected_site_revision: int):
        with repo.tx(True) as t:
            t.site(expected_site_revision)
            term = t.one("SELECT * FROM terms WHERE id=?", tid)
            url = f"/{term['kind']}/{tid}/"
            for main in settings(t)["menu"]:
                if any(link["url"] == url for link in [main, *main["children"]]):
                    raise Error(409, "MENU", "请先移除对应菜单链接：" + main["title"])
            name = term["name"]
            if term["kind"] == "category":
                t.execute(
                    "UPDATE content_entries SET category='' WHERE collection='articles' AND category=?",
                    name,
                )
            else:
                for row in t.rows(
                    "SELECT entry_id,tags FROM content_entries WHERE collection='articles'"
                ):
                    tags = json.loads(row["tags"])
                    if name in tags:
                        t.update(
                            "content_entries",
                            "entry_id=?",
                            row["entry_id"],
                            tags=dump([x for x in tags if x != name]),
                        )
            t.execute("DELETE FROM terms WHERE id=?", tid)
            return {"site_revision": t.bump()}

    @app.put("/api/knowledge")
    def configure(body: Settings, r: Request):
        def put(t):
            t.site(body.expected_site_revision)
            if not body.title.strip():
                raise Error(422, "TITLE", "请填写站点标题")
            # Older admin clients omit the fields added after their release.
            values = body.model_dump(
                exclude={"title", "expected_site_revision"}, exclude_unset=True
            )
            config = {**settings(t), **values}
            base = config["article_base_url"].strip()
            if base:
                try:
                    parts = urlsplit(base)
                    if (
                        not re.fullmatch(
                            r"https?://[a-zA-Z0-9.-]+(?::[0-9]+)?(?:/[^\s?#\\]*)?", base
                        )
                        or not parts.hostname
                        or parts.port == 0
                    ):
                        raise ValueError
                except ValueError:
                    raise Error(
                        422,
                        "ARTICLE_URL",
                        "请填写有效的 HTTP(S) 站点地址，不含账号、查询参数或锚点",
                    ) from None
            available = term_routes(t)
            for main in body.menu:
                for link in [main, *main.children]:
                    if not link.title.strip() or not (
                        (link is main and main.children and not link.url)
                        or link.url in available
                        or re.fullmatch(
                            r"/(?:articles/[a-z0-9_-]+/)?|https?://[a-zA-Z0-9.-]+(?::\d+)?(?:/[^\s\\]*)?",
                            link.url,
                        )
                    ):
                        raise Error(
                            422,
                            "MENU",
                            "请填写菜单名称，链接可选首页、文章、分类、标签或完整的 HTTP(S) 网址",
                        )
            if body.icon:
                t.one(
                    "SELECT 1 FROM assets WHERE asset_id=? AND deleted_at IS NULL AND mime_type LIKE 'image/%' AND NOT EXISTS (SELECT 1 FROM article_files f WHERE f.asset_id=assets.asset_id)",
                    body.icon,
                )
            t.update("site_state", "id=1", title=body.title.strip())
            t.execute(
                "INSERT OR REPLACE INTO site_settings VALUES('knowledge',?)",
                dump(
                    {
                        **config,
                        "article_base_url": base.rstrip("/"),
                    }
                ),
            )
            return {"site_revision": t.bump()}

        return mutate(r, body.model_dump(exclude_unset=True), put)

    @app.post("/api/knowledge/assets/icon", status_code=201)
    def upload_icon(r: Request, file: UploadFile, expected_site_revision: int = Form()):
        data = normalize(
            repo,
            check_name(file),
            file.content_type,
            file.file.read(repo.limit + 1),
            "站点图标",
        )

        def put(t):
            t.site(expected_site_revision)
            key = uid()
            t.insert("assets", asset_id=key, **data)
            return {"asset_id": key, "site_revision": t.bump()}

        return mutate(r, [expected_site_revision, data], put)

    @app.post("/api/knowledge/articles", status_code=201)
    def create(r: Request, file: UploadFile, expected_site_revision: int = Form()):
        data = markdown(file)

        def put(t):
            t.site(expected_site_revision)
            eid = uid()
            t.insert(
                "content_entries",
                entry_id=eid,
                slug=eid,
                collection="articles",
                fields="{}",
                published_at=now(),
                status="draft",
                **data,
            )
            return {"entry_id": eid, "site_revision": t.bump()}

        return mutate(r, [expected_site_revision, data], put)

    @app.post("/api/knowledge/articles/{eid}/replace")
    def replace(
        eid: str, r: Request, file: UploadFile, expected_site_revision: int = Form()
    ):
        data = markdown(file)

        def put(t):
            article(t, eid, expected_site_revision)
            t.update("content_entries", "entry_id=?", eid, **data)
            return {"site_revision": t.bump()}

        return mutate(r, [expected_site_revision, data], put)

    @app.patch("/api/knowledge/articles/{eid}")
    def classify(eid: str, r: Request, body: Metadata):
        def put(t):
            old = article(t, eid, body.expected_site_revision)
            tags = list(dict.fromkeys(x.strip() for x in body.tags if x.strip()))
            if any(len(x) > 40 for x in tags):
                raise Error(422, "TAG", "单个标签最多 40 个字")
            known = {(x["kind"], x["name"]) for x in terms(t)}
            if (body.category and ("category", body.category) not in known) or any(
                ("tag", tag) not in known for tag in tags
            ):
                raise Error(422, "TERM", "请从已有分类和标签中选择")
            manual = old["manual_date"]
            date = old["published_at"]
            if "published_at" in body.model_fields_set:
                manual = body.published_at is not None
                if manual:
                    try:
                        stamp = datetime.fromisoformat(body.published_at)
                        if not stamp.tzinfo:
                            raise ValueError
                        date = stamp.astimezone(UTC).isoformat()
                    except (ValueError, OverflowError):
                        raise Error(
                            422, "DATE", "发布时间必须是带时区的有效日期"
                        ) from None
                else:
                    date = now()
            if not manual and old["status"] == "draft" and body.status == "published":
                date = now()
            t.update(
                "content_entries",
                "entry_id=?",
                eid,
                status=body.status,
                pinned=old["pinned"] if body.pinned is None else body.pinned,
                hidden=old["hidden"] if body.hidden is None else body.hidden,
                manual_date=manual,
                published_at=date,
                category=body.category.strip(),
                tags=dump(tags),
            )
            return {"site_revision": t.bump()}

        return mutate(r, body.model_dump(exclude_unset=True), put)

    @app.post("/api/knowledge/articles/{eid}/assets", status_code=201)
    def attach(
        eid: str, r: Request, file: UploadFile, expected_site_revision: int = Form()
    ):
        name = check_name(file)
        raw = file.file.read(repo.limit + 1)
        if len(raw) > repo.limit:
            raise Error(413, "SIZE", "文件过大")
        mime = file.content_type
        ext = Path(name).suffix.lower()
        if ext == ".txt" and mime == "text/plain" and b"\0" not in raw and raw:
            try:
                raw.decode("utf8")
            except UnicodeDecodeError:
                raise Error(422, "UTF8", "文本附件需要 UTF-8 编码") from None
            data = store(repo, raw, mime, name)
        elif (
            ext == ".pdf"
            and mime == "application/pdf"
            and raw.startswith(b"%PDF-")
            and raw.rstrip().endswith(b"%%EOF")
        ):
            data = store(repo, raw, mime, name)
        else:
            data = normalize(repo, name, mime, raw, name)

        def put(t):
            article(t, eid, expected_site_revision)
            key = uid()
            t.insert("assets", asset_id=key, **data)
            t.insert("article_files", entry_id=eid, filename=name, asset_id=key)
            return {
                "asset_id": key,
                "sha256": data["sha256"],
                "site_revision": t.bump(),
            }

        return mutate(r, [expected_site_revision, data], put)

    @app.delete("/api/knowledge/articles/{eid}/assets/{aid}")
    def detach(eid: str, aid: str, expected_site_revision: int):
        with repo.tx(True) as t:
            article(t, eid, expected_site_revision)
            detach_file(t, eid, aid)
            return {"site_revision": t.bump()}

    @app.post("/api/knowledge/articles/{eid}/assets/delete")
    def delete_attachments(eid: str, body: AttachmentBatch, r: Request):
        def remove(t):
            for f in selected_files(t, eid, body):
                detach_file(t, eid, f["asset_id"])
            return {"site_revision": t.bump()}

        return mutate(r, body.model_dump(), remove)

    @app.post(
        "/api/knowledge/articles/{eid}/assets/download",
        response_class=StreamingResponse,
        responses={
            200: {
                "content": {
                    "application/zip": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                }
            }
        },
    )
    def download_attachments(eid: str, body: AttachmentBatch):
        with repo.tx() as t:
            files = selected_files(t, eid, body)
        for f in files:
            path = repo.media / f["sha256"]
            if (
                not re.fullmatch("[a-f0-9]{64}", f["sha256"])
                or path.is_symlink()
                or not path.is_file()
                or path.stat().st_size != f["bytes"]
            ):
                raise Error(409, "FILE", "附件缺失或不完整")
        return StreamingResponse(
            attachment_zip(repo.media, files),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="attachments.zip"'},
        )

    @app.post("/api/knowledge/builds", status_code=202)
    def build(body: Revision, r: Request):
        return mutate(
            r, body.model_dump(), lambda t: snapshot(t, body.expected_site_revision)
        )
