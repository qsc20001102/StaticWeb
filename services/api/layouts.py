import json
from hashlib import sha256
from typing import Literal

from fastapi import Request

from services.common.db import Error, dump, uid
from services.common.theme import migrate
from services.common.validate import validate

from .main import Name, Revision


class Style(Revision):
    theme: dict


class Layout(Revision):
    name: Name
    document: dict
    kind: Literal["header", "footer", "template", "block"]


def compose(t, doc):
    layouts = t.rows(
        "SELECT * FROM site_layouts WHERE kind IN ('header','footer') ORDER BY name"
    )
    if not layouts:
        return doc
    doc = migrate(doc)
    for row in layouts:
        part = json.loads(row["document"])

        def prefix(n, layout_id=row["layout_id"]):
            n["id"] = "l" + sha256((layout_id + n["id"]).encode()).hexdigest()[:40]
            for c in n["children"]:
                prefix(c)

        prefix(part["root"])
        if "theme" in part:
            theme = doc.setdefault("theme", part["theme"])
            for k in ["tokens", "classes"]:
                theme[k] = {**part["theme"][k], **theme[k]}
        nodes = part["root"]["children"]
        if row["kind"] == "header":
            doc["root"]["children"][:0] = nodes
        else:
            doc["root"]["children"].extend(nodes)
    return validate(doc)


def install(app, repo, mutate):
    @app.put("/api/styles")
    def styles(r: Request, body: Style):
        def put(t):
            t.site(body.expected_site_revision)
            validate(
                {
                    "schema_version": 2,
                    "document_id": "theme",
                    "root": {"id": "root", "type": "PageRoot", "children": []},
                    "theme": body.theme,
                }
            )
            t.execute(
                "INSERT OR REPLACE INTO site_settings VALUES ('theme',?)",
                dump(body.theme),
            )
            for p in t.pages():
                row = t.page(p["page_id"])
                doc = migrate(row["document"])
                doc["theme"] = body.theme
                t.save(p["page_id"], validate(doc), row["revision_no"] + 1)
            return {"site_revision": t.bump()}

        return mutate(r, body.model_dump(), put)

    @app.get("/api/layouts")
    def layouts():
        with repo.tx() as t:
            return [
                dict(row, document=json.loads(row["document"]))
                for row in t.rows("SELECT * FROM site_layouts ORDER BY kind,name")
            ]

    @app.post("/api/layouts", status_code=201)
    def save_layout(r: Request, body: Layout):
        def put(t):
            t.site(body.expected_site_revision)
            validate(body.document, {a["asset_id"] for a in t.assets()})
            if body.kind in ["header", "footer"]:
                t.execute("DELETE FROM site_layouts WHERE kind=?", body.kind)
            lid = uid()
            t.insert(
                "site_layouts",
                layout_id=lid,
                name=body.name,
                kind=body.kind,
                document=dump(body.document),
            )
            return {"layout_id": lid, "site_revision": t.bump()}

        return mutate(r, body.model_dump(), put)

    @app.delete("/api/layouts/{lid}")
    def remove(lid: str, expected_site_revision: int):
        with repo.tx(True) as t:
            t.site(expected_site_revision)
            if not t.execute(
                "DELETE FROM site_layouts WHERE layout_id=?", lid
            ).rowcount:
                raise Error(404, "MISSING", "布局不存在")
            return {"site_revision": t.bump()}

    @app.get("/api/pages/{pid}/history")
    def history(pid: str):
        with repo.tx() as t:
            return [
                dict(row, document=json.loads(row["document"]))
                for row in t.rows(
                    "SELECT * FROM page_revisions WHERE page_id=? ORDER BY revision_no DESC LIMIT 100",
                    pid,
                )
            ]
