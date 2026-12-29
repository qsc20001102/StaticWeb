import copy
import html
import json
import re
from datetime import UTC, datetime
from typing import Literal

import nh3
from fastapi import Form, Request, UploadFile
from pydantic import Field

from services.common.db import Error, dump, now, uid
from services.common.media import normalize
from services.common.validate import validate

from .layouts import compose
from .main import Model, Name, slug


class Entry(Model):
    title: Name
    slug: Name
    collection: Name = "articles"
    summary: str = Field(default="", max_length=500)
    body: str = Field(max_length=100000)
    cover: str | None = None
    status: Literal["draft", "published"] = "draft"
    published_at: str | None = None
    fields: dict[str, str] = Field(default_factory=dict)
    expected_site_revision: int | None = None


class Collection(Model):
    title: Name
    slug: Name
    fields: list[str] = Field(max_length=20)
    template: dict | None = None


def get_entries(t, live=False):
    query = "SELECT * FROM content_entries"
    args = []
    if live:
        query += " WHERE hidden=0 AND status='published' AND published_at<=?"
        args.append(now())
    return [
        dict(row, fields=json.loads(row["fields"]))
        for row in t.rows(query + " ORDER BY published_at DESC,entry_id DESC", *args)
    ]


def collections(t):
    return [
        dict(
            row,
            fields=json.loads(row["fields"]),
            template=json.loads(row["template"]) if row["template"] else None,
        )
        for row in t.rows("SELECT * FROM content_collections ORDER BY slug")
    ]


def walk(n):
    yield n
    for child in n["children"]:
        yield from walk(child)


def install(app, repo, mutate):
    @app.get("/api/collections")
    def get_collections():
        with repo.tx() as t:
            return collections(t)

    @app.post("/api/collections", status_code=201)
    def add_collection(body: Collection, r: Request):
        def put(t):
            key = slug(body.slug)
            if len(set(body.fields)) != len(body.fields) or any(
                not re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,31}", x) for x in body.fields
            ):
                raise Error(422, "FIELDS", "字段名须唯一并以英文字母开头")
            if body.template:
                validate(body.template, {a["asset_id"] for a in t.assets()})
                details = [
                    n
                    for n in walk(body.template["root"])
                    if n["type"] == "ArticleDetail"
                ]
                if len(details) != 1 or details[0]["props"]["collection"] != key:
                    raise Error(422, "TEMPLATE", "请放置一个匹配的详情组件")
            t.execute(
                "INSERT INTO content_collections VALUES(?,?,?,?) ON CONFLICT(slug) DO UPDATE SET title=excluded.title,fields=excluded.fields,template=excluded.template",
                key,
                body.title,
                dump(body.fields),
                dump(body.template) if body.template else None,
            )
            return {"slug": key, "site_revision": t.bump()}

        return mutate(r, body.model_dump(), put)

    @app.get("/api/entries")
    def entries():
        with repo.tx() as t:
            return get_entries(t)

    def write(body, r, eid=None):
        clean = html.unescape(
            nh3.clean(
                body.body, tags=set(), clean_content_tags={"script", "style", "iframe"}
            )
        )
        try:
            date = datetime.fromisoformat(body.published_at or now())
            if not date.tzinfo:
                raise ValueError
            published = date.astimezone(UTC).isoformat()
        except ValueError:
            raise Error(422, "DATE", "发布时间必须带时区") from None

        def put(t):
            t.site(body.expected_site_revision)
            cols = json.loads(
                t.one(
                    "SELECT fields FROM content_collections WHERE slug=?",
                    body.collection,
                )["fields"]
            )
            if set(body.fields) - set(cols) or any(
                len(x) > 5000 for x in body.fields.values()
            ):
                raise Error(422, "FIELDS", "字段不存在或过长")
            if body.cover:
                t.one(
                    "SELECT asset_id FROM assets WHERE asset_id=? AND deleted_at IS NULL AND NOT EXISTS (SELECT 1 FROM article_files f WHERE f.asset_id=assets.asset_id)",
                    body.cover,
                )
            data = body.model_dump(exclude={"expected_site_revision"})
            data.update(
                body=clean,
                slug=slug(body.slug),
                fields=dump(body.fields),
                published_at=published,
            )
            if data["slug"] == "page":
                raise Error(422, "RESERVED", "分页路径已保留")
            key = eid or uid()
            if eid:
                if t.one(
                    "SELECT source_name FROM content_entries WHERE entry_id=?", eid
                )["source_name"]:
                    raise Error(409, "MARKDOWN", "请重新导入 Markdown 文件")
                t.update("content_entries", "entry_id=?", eid, **data)
            else:
                t.insert("content_entries", entry_id=key, **data)
            return {"entry_id": key, "slug": data["slug"], "site_revision": t.bump()}

        return mutate(r, body.model_dump(), put)

    @app.post("/api/entries", status_code=201)
    def add_entry(body: Entry, r: Request):
        return write(body, r)

    @app.put("/api/entries/{eid}")
    def update_entry(eid: str, body: Entry, r: Request):
        return write(body, r, eid)

    @app.delete("/api/entries/{eid}")
    def delete_entry(eid: str, expected_site_revision: int):
        with repo.tx(True) as t:
            t.site(expected_site_revision)
            t.execute(
                "UPDATE assets SET deleted_at=? WHERE asset_id IN (SELECT asset_id FROM article_files WHERE entry_id=?)",
                now(),
                eid,
            )
            if not t.execute(
                "DELETE FROM content_entries WHERE entry_id=?", eid
            ).rowcount:
                raise Error(404, "MISSING", "内容不存在")
            return {"site_revision": t.bump()}

    @app.put("/api/assets/{aid}")
    def replace(aid: str, r: Request, file: UploadFile, alt: str = Form("")):
        data = normalize(
            repo, file.filename, file.content_type, file.file.read(repo.limit + 1), alt
        )

        def put(t):
            if t.one(
                "SELECT 1 FROM article_files WHERE asset_id=?", aid, required=False
            ):
                raise Error(409, "REFERENCED", "请在文章附件中管理")
            t.one(
                "SELECT asset_id FROM assets WHERE asset_id=? AND deleted_at IS NULL",
                aid,
            )
            t.update("assets", "asset_id=?", aid, **data)
            return dict(data, asset_id=aid, site_revision=t.bump())

        return mutate(r, data, put)

    @app.delete("/api/assets/{aid}")
    def remove(aid: str):
        with repo.tx(True) as t:
            docs = t.rows(
                "SELECT document FROM page_documents UNION ALL SELECT document FROM site_layouts UNION ALL SELECT template AS document FROM content_collections WHERE template IS NOT NULL"
            )
            count = sum(
                n.get("props", {}).get("asset_id") == aid
                for d in docs
                for n in walk(json.loads(d["document"])["root"])
            )
            count += t.one("SELECT COUNT(*) n FROM content_entries WHERE cover=?", aid)[
                "n"
            ]
            count += t.one(
                "SELECT COUNT(*) n FROM article_files WHERE asset_id=?", aid
            )["n"]
            count += t.one(
                "SELECT COUNT(*) n FROM site_settings WHERE name='knowledge' AND json_extract(value,'$.icon')=?",
                aid,
            )["n"]
            if count:
                raise Error(409, "REFERENCED", f"仍有 {count} 处引用，请先移除")
            t.one("SELECT * FROM assets WHERE asset_id=? AND deleted_at IS NULL", aid)
            t.update("assets", "asset_id=?", aid, deleted_at=now())
            return {"site_revision": t.bump()}


def expand(t, pages):
    entries = get_entries(t, True)
    cols = {c["slug"]: c for c in collections(t)}
    theme = t.one("SELECT value FROM site_settings WHERE name='theme'", required=False)

    def node(kind, props=None, children=None, **styles):
        return {
            "id": "tmp",
            "type": kind,
            "props": props or {},
            "classes": [],
            "style_overrides": {"base": styles},
            "children": children or [],
        }

    def link(label, url):
        return node("Link", {"href": url, "text": label, "variant": "plain"})

    def text(label):
        return node("Text", {"text": label})

    def heading(label):
        return node("Heading", {"text": label, "level": 1})

    def listing(key, items):
        result = []
        for e in items:
            result.append(link(e["title"], "/" + key + "/" + e["slug"] + "/"))
            if e["summary"]:
                result.append(text(e["summary"]))
        return result or [text("暂无内容")]

    def detail(key, e):
        nodes = [heading(e["title"]), text(e["published_at"][:10])]
        if e["cover"]:
            nodes.append(node("Image", {"asset_id": e["cover"], "alt": e["title"]}))
        for line in e["body"].splitlines():
            for i in range(0, len(line), 9000):
                nodes.append(text(line[i : i + 9000]))
        for k, v in sorted(e["fields"].items()):
            nodes.append(text(k + " · " + v))
        nodes.append(link("返回" + cols[key]["title"], "/" + key + "/"))
        return nodes

    def fill(doc, entry=None):
        taken = {n["id"] for n in walk(doc["root"]) if n["id"] != "tmp"}
        counter = 0

        def visit(n):
            nonlocal counter
            if n["type"] in ["CollectionList", "ArticleDetail"]:
                k = n["props"]["collection"]
                if k not in cols:
                    raise Error(422, "COLLECTION", "集合不存在")
                if n["type"] == "ArticleDetail":
                    chosen = entry or next(
                        (item for item in entries if item["collection"] == k), None
                    )
                    if chosen and chosen["collection"] != k:
                        raise Error(422, "DETAIL", "集合与详情模板不匹配")
                    children = detail(k, chosen) if chosen else [text("暂无内容")]
                else:
                    children = listing(
                        k, [e for e in entries if e["collection"] == k][:10]
                    )
                    if k != "articles" or any(e["collection"] == k for e in entries):
                        children.append(link("全部" + cols[k]["title"], "/" + k + "/"))
                n.update(type="Div", props={}, children=children)
            if n["id"] == "tmp":
                counter += 1
                while "auto" + str(counter) in taken:
                    counter += 1
                n["id"] = "auto" + str(counter)
            for child in n["children"]:
                visit(child)

        visit(doc["root"])
        return validate(doc)

    def add(route, title, nodes, entry=None, template=None):
        doc = (
            copy.deepcopy(template)
            if template
            else {
                "schema_version": 2,
                "document_id": "generated",
                "root": {
                    "id": "generatedRoot",
                    "type": "PageRoot",
                    "children": [
                        node(
                            "Container",
                            children=[
                                node(
                                    "Flex",
                                    children=nodes,
                                    gap="18px",
                                    flex_direction="column",
                                )
                            ],
                            max_width="850px",
                            padding="32px",
                        )
                    ],
                },
            }
        )
        if theme and not template:
            doc["theme"] = json.loads(theme["value"])
        doc = compose(t, fill(doc, entry))
        pages.append(
            {
                "route": route,
                "name": title,
                "description": entry["summary"] if entry else title,
                "document": doc,
            }
        )

    for page in pages:
        page["document"] = fill(page["document"])
    for key, col in cols.items():
        items = [e for e in entries if e["collection"] == key]
        if key == "articles" and not items:
            continue
        total = max(1, (len(items) + 9) // 10)

        def url(i, key=key):
            return "/" + key + ("/" if i == 1 else f"/page/{i}/")

        for i in range(1, total + 1):
            rows = [heading(col["title"]), *listing(key, items[(i - 1) * 10 : i * 10])]
            if i > 1:
                rows.append(link("上一页", url(i - 1)))
            if i < total:
                rows.append(link("下一页", url(i + 1)))
            add(url(i), col["title"], rows)
        for entry in items:
            add(
                "/" + key + "/" + entry["slug"] + "/",
                entry["title"],
                detail(key, entry),
                entry,
                col["template"],
            )
    if len({p["route"] for p in pages}) != len(pages):
        raise Error(409, "ROUTE_CONFLICT", "页面与集合路径重复")
