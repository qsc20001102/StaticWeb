import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

from services.worker.run import Worker
from tests.test_content import create_entry


def rev(c):
    return c.get("/api/site").json()["site_revision"]


def upload(c, path, name, data, mime="text/markdown", **kw):
    return c.write(
        "knowledge/" + path,
        files={"file": (name, data, mime)},
        data={"expected_site_revision": rev(c)},
        **kw,
    )


def test_appearance(auth):
    c = auth
    state = c.get("/api/knowledge").json()
    assert (state["tone"], state["icon_shape"]) == ("free", "square")
    cfg = {k: state[k] for k in ("title", "description", "icp", "icon", "menu")}

    def save(**changes):
        return c.write(
            "knowledge", dict(cfg, expected_site_revision=rev(c), **changes), "put"
        )

    assert save(tone="auto").status_code == 422
    assert save(icon_shape="triangle").status_code == 422
    cfg["icon"] = upload(
        c,
        "assets/icon",
        "icon.png",
        Path("contracts/forest.png").read_bytes(),
        "image/png",
    ).json()["asset_id"]
    assert save(tone="dark", icon_shape="circle").is_success
    assert save().is_success
    state = c.get("/api/knowledge").json()
    assert (state["tone"], state["icon_shape"]) == ("dark", "circle")
    bid = c.write("knowledge/builds", {"expected_site_revision": rev(c)}).json()[
        "build_id"
    ]
    assert save(tone="light", icon_shape="rounded").is_success
    assert Worker(c.repo).step()
    job = c.get("/api/builds/" + bid).json()
    index = c.get(job["preview_url"]).text
    assert 'class="dark"' in index and 'id="mode"' not in index
    assert 'data-shape="circle"' in index

    favicon = index.split('<link rel="icon" href="')[1].split('"')[0]
    with Image.open(BytesIO(c.get(job["preview_url"] + favicon).content)) as icon:
        assert icon.size == (64, 64)
        assert icon.getpixel((0, 0))[3] == 0
        assert icon.getpixel((32, 32))[3] == 255


def test_knowledge(auth):
    c = auth
    assert upload(c, "articles", "x.txt", b"hi").status_code == 422
    assert upload(c, "articles", "x.md", b"\xff").status_code == 422
    old = create_entry(c, "old")
    r = upload(
        c,
        "articles",
        "笔记.md",
        "---\ntitle: metadata-only\ndate: 2026-12-29\n---\n# 标题\n\n## 小节\n\n**你好** ![图](./assets/图.png) [文档](a.txt)\n\n<script>alert(0)</script>".encode(),
    )
    assert r.status_code == 201, r.text
    eid = r.json()["entry_id"]
    state = c.get("/api/knowledge").json()
    assert {e["entry_id"] for e in state["articles"]} == {eid, old["entry_id"]}
    path = f"articles/{eid}/assets"
    img = Path("contracts/forest.png").read_bytes()
    a = upload(c, path, "图.png", img, "image/png").json()
    assert upload(c, path, "图.png", img, "image/png").status_code == 409
    assert upload(c, path, "a.txt", b"ok", "text/plain").is_success
    assert upload(c, path, "../bad.txt", b"ok", "text/plain").status_code == 422
    assert upload(c, "articles", "secret.md", b"# secret").is_success
    for kind, name in [("category", "技术"), ("tag", "记录")]:
        assert c.write(
            "knowledge/terms",
            {"kind": kind, "name": name, "expected_site_revision": rev(c)},
        ).is_success
    body = {
        "category": "技术",
        "tags": ["记录", "记录"],
        "status": "published",
        "expected_site_revision": rev(c),
    }
    assert c.write("knowledge/articles/" + eid, body, "patch").is_success
    assert c.write("knowledge/articles/" + eid, body, "patch").status_code == 409
    icon = upload(c, "assets/icon", "icon.png", img, "image/png").json()
    assert icon["asset_id"] != a["asset_id"]
    cfg = {
        "title": "手记",
        "description": "简介",
        "icp": "备案号",
        "icon": icon["asset_id"],
        "menu": [
            {
                "title": "专题",
                "url": "",
                "children": [{"title": "首页", "url": "javascript:bad"}],
            }
        ],
        "expected_site_revision": rev(c),
    }
    assert c.write("knowledge", cfg, "put").status_code == 422
    cfg["menu"][0]["children"][0]["url"] = "/"
    assert c.write("knowledge", cfg, "put").is_success
    bid = c.write("knowledge/builds", {"expected_site_revision": rev(c)}).json()[
        "build_id"
    ]
    assert upload(c, "articles/" + eid + "/replace", "new.md", b"# Updated").is_success
    assert Worker(c.repo).step()
    job = c.get("/api/builds/" + bid).json()
    assert job["status"] == "succeeded", job
    index = c.get(job["preview_url"]).text
    assert all(x in index for x in ("标题", "技术", "记录", "备案号", "专题", "old"))
    # The header must no longer download the full-resolution icon.
    assert a["sha256"] not in index
    logo = re.search(r'<a class="brand"[^>]*><img src="([^"]+)"', index)[1]
    with Image.open(BytesIO(c.get(job["preview_url"] + logo).content)) as thumb:
        assert thumb.size == (96, 96)
    assert "secret" not in index
    assert "metadata-only" not in index
    detail = c.get(job["preview_url"] + "articles/" + eid + "/").text
    assert (
        "<strong>你好</strong>" in detail
        and "<script>alert" not in detail
        and a["sha256"] in detail
    )
    img_tag = re.search(r'<img [^>]*data-original="[^"]+"[^>]*>', detail)[0]
    assert 'loading="lazy"' in img_tag and 'decoding="async"' in img_tag
    assert 'width="1448"' in img_tag and 'height="1086"' in img_tag
    assert f'data-original="../../assets/images/{a["sha256"]}.png"' in img_tag
    origin = c.get(job["preview_url"] + "assets/images/" + a["sha256"] + ".png").content
    assert origin == (c.repo.media / a["sha256"]).read_bytes()
    candidates = re.search(r'srcset="([^"]+)"', img_tag)[1].split(", ")
    assert [x.split()[1] for x in candidates] == ["480w", "960w", "1448w"]
    for candidate in candidates:
        url, width = candidate.split()
        assert url.startswith("../../assets/images/") and url.endswith(".webp")
        data = c.get(job["preview_url"] + url.removeprefix("../../")).content
        assert len(data) < len(origin)
        with Image.open(BytesIO(data)) as pic:
            assert pic.format == "WEBP" and pic.width == int(width[:-1])
    assert 'id="attachments"' not in detail
    assert "metadata-only" not in detail and 'href="#section-1"' in detail
    assert "data-number" not in detail
    assert 'id="section-1">小节</h2>' in detail
    assert "Updated" not in detail and ".txt" in detail


def test_upgrade_from_002(tmp_path):
    import secrets

    from alembic import command
    from alembic.config import Config

    from services.common.db import Repo

    repo = Repo(tmp_path)
    cfg = Config()
    cfg.set_main_option("script_location", "services/common/migrations")
    with repo.engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "002")
        conn.exec_driver_sql("""INSERT INTO content_entries VALUES
        ('legacy','articles','旧文章','old','简介','**原文**',NULL,'published','2020-01-01T00:00:00Z','{}')""")
    repo.setup("owner", secrets.token_urlsafe(18))
    with repo.tx() as t:
        row = t.one("SELECT * FROM content_entries WHERE entry_id='legacy'")
        assert (
            row["source_name"] is None and row["tags"] == "[]" and row["category"] == ""
        )
        assert row["body"] == "**原文**"


def test_folder_boundary(auth):
    c = auth
    ids = [
        upload(c, "articles", "a.md", b"# test").json()["entry_id"] for _ in range(2)
    ]
    paths = [f"articles/{eid}/assets" for eid in ids]
    first = upload(c, paths[0], "a.txt", b"first", "text/plain").json()["asset_id"]
    second = upload(c, paths[1], "a.txt", b"second", "text/plain").json()["asset_id"]
    assert first != second
    assert (
        upload(c, paths[0], "bad.pdf", b"wrong", "application/pdf").status_code == 422
    )
    assert upload(
        c, paths[0], "file.pdf", b"%PDF-1.4\n%%EOF", "application/pdf"
    ).is_success
    assert c.delete("/api/assets/" + first).status_code == 409
    for i, status in [(1, 404), (0, 200)]:
        assert (
            c.delete(
                f"/api/knowledge/{paths[i]}/{first}?expected_site_revision={rev(c)}"
            ).status_code
            == status
        )
    assert c.get("/api/assets/" + second + "/content").content == b"second"
    assert c.delete(f"/api/entries/{ids[0]}?expected_site_revision={rev(c)}").is_success
    assert len(c.get("/api/knowledge").json()["articles"]) == 1


def test_cookie_isolated_on_same_ip(client):
    res = client.get(
        "/api/auth/session", headers={"host": "localhost:28080", "cookie": ""}
    )
    assert set(res.cookies.keys()) == {"session_28080"}


def test_batch_attachments(auth):
    c = auth
    folders = []
    for name in ("A", "B"):
        eid = upload(c, "articles", name + ".md", f"# {name}".encode()).json()[
            "entry_id"
        ]
        folders.append(f"articles/{eid}/assets")
    path = "knowledge/" + folders[0]

    def attach(folder, name, data):
        return upload(c, folder, name, data, "text/plain").json()["asset_id"]

    first = attach(folders[0], "笔记.txt", b"one")
    second = attach(folders[0], "two.txt", b"two")
    extra = attach(folders[0], "extra.txt", b"keep")
    other = attach(folders[1], "笔记.txt", b"other")
    before = rev(c)
    body = {"expected_site_revision": before, "asset_ids": [first, second]}
    for endpoint in (path + "/download", path + "/delete"):
        assert c.write(endpoint, dict(body, asset_ids=[])).status_code == 422
        assert (
            c.write(endpoint, dict(body, asset_ids=[first, first])).status_code == 422
        )
        assert (
            c.write(endpoint, dict(body, asset_ids=[first, other])).status_code == 404
        )
        assert (
            c.write(endpoint, dict(body, expected_site_revision=before - 1)).status_code
            == 409
        )
    response = c.write(path + "/download", body)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(response.content)) as z:
        assert {f: z.read(f) for f in z.namelist()} == {
            "笔记.txt": b"one",
            "two.txt": b"two",
        }
    assert rev(c) == before
    for _ in range(2):
        assert c.write(path + "/delete", body, key="remove").json() == {
            "site_revision": before + 1
        }
    assert rev(c) == before + 1
    for aid in (first, second):
        assert c.get(f"/api/assets/{aid}/content").status_code == 404
    for aid in (extra, other):
        assert c.get(f"/api/assets/{aid}/content").is_success


def test_files_do_not_escape_folder(auth):
    c = auth
    eid = upload(c, "articles", "file.md", b"# doc").json()["entry_id"]
    path = f"articles/{eid}/assets"
    aid = upload(c, path, "notes.txt", b"notes", "text/plain").json()["asset_id"]
    assert not any(a["asset_id"] == aid for a in c.get("/api/assets").json())
    assert c.delete(
        f"/api/knowledge/{path}/{aid}?expected_site_revision={rev(c)}"
    ).is_success
    assert c.get(f"/api/assets/{aid}/content").status_code == 404


def test_terms(auth):
    c = auth
    eid = upload(c, "articles", "a.md", b"# Source").json()["entry_id"]
    url = "knowledge/articles/" + eid
    term = {"kind": "tag", "name": "A", "expected_site_revision": rev(c)}
    assert c.write("knowledge/terms", term).is_success
    assert c.get("/api/" + url + "/source").json()["body"] == "# Source"
    meta = {
        "status": "published",
        "category": "",
        "tags": ["B"],
        "expected_site_revision": rev(c),
    }
    assert c.write(url, meta, "patch").status_code == 422
    meta["tags"] = ["A"]
    assert c.write(url, meta, "patch").is_success
    tid = c.get("/api/knowledge").json()["terms"][0]["id"]
    assert c.delete(
        f"/api/knowledge/terms/{tid}?expected_site_revision={rev(c)}"
    ).is_success
    data = c.get("/api/knowledge").json()
    assert data["terms"] == data["articles"][0]["tags"] == []


def test_upgrade_terms_from_003(tmp_path):
    import secrets

    from alembic import command
    from alembic.config import Config

    from services.common.db import Repo

    repo = Repo(tmp_path)
    cfg = Config()
    cfg.set_main_option("script_location", "services/common/migrations")
    with repo.engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "003")
        conn.exec_driver_sql(
            """INSERT INTO site_settings VALUES ('knowledge','{"description":"original","menu":[]}')"""
        )
        conn.exec_driver_sql("""INSERT INTO content_entries VALUES
        ('old','articles','旧文章','old','简介','原文',NULL,'published','2020-01-01T00:00:00Z','{}','old.md','学习','["笔记","记录"]')""")
    repo.setup("owner", secrets.token_urlsafe(18))
    with repo.tx() as t:
        assert t.one(
            "SELECT json_extract(value,'$.article_base_url') url,json_extract(value,'$.description') description FROM site_settings WHERE name='knowledge'"
        ) == {"url": "", "description": "original"}
        assert (
            t.one("""SELECT json_extract(value,'$.tone') tone,
        json_extract(value,'$.icon_shape') shape FROM site_settings WHERE name='knowledge'""")
            == {"tone": "free", "shape": "square"}
        )
        assert t.one(
            "SELECT pinned,hidden,manual_date FROM content_entries WHERE entry_id='old'"
        ) == {"hidden": 0, "manual_date": 0, "pinned": 0}
        assert {(x["kind"], x["name"]) for x in t.rows("SELECT * FROM terms")} == {
            ("category", "学习"),
            ("tag", "笔记"),
            ("tag", "记录"),
        }


def test_unlisted_and_dates(auth, monkeypatch):
    c = auth
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.test")
    body = (
        "# Unlisted\n\n[link](https://example.org)\n\n```mermaid\n"
        + Path("tests/flowchart.mmd").read_text()
        + "\n```\n\n```mermaid\nflowchart LR\n中文A <--通讯--> 系统B\n系统B <--Test Link--> C\n```"
    )
    eid = upload(c, "articles", "a.md", body.encode()).json()["entry_id"]
    url = "knowledge/articles/" + eid
    meta = {
        "category": "",
        "status": "draft",
        "tags": [],
        "hidden": True,
        "published_at": "2022-01-01T18:00:00+08:00",
        "expected_site_revision": rev(c),
    }
    assert c.write(url, meta, "patch").is_success
    meta.pop("published_at")
    meta.pop("hidden")
    meta.update(status="published", expected_site_revision=rev(c))
    assert c.write(url, meta, "patch").is_success
    a = c.get("/api/knowledge").json()["articles"][0]
    assert a["hidden"] and a["published_at"] == "2022-01-01T10:00:00+00:00"
    path = "/articles/" + eid + "/"
    cfg = {
        "title": "Test",
        "description": "",
        "icon": None,
        "icp": "",
        "menu": [
            {
                "title": "test menu",
                "url": "",
                "children": [{"title": "Unlisted", "url": path}],
            }
        ],
        "expected_site_revision": rev(c),
    }
    assert c.write("knowledge", cfg, "put").is_success
    bid = c.write("knowledge/builds", {"expected_site_revision": rev(c)}).json()[
        "build_id"
    ]
    assert Worker(c.repo).step()
    job = c.get("/api/builds/" + bid).json()
    assert job["status"] == "succeeded", job
    base = job["preview_url"]
    index = c.get(base).text
    assert eid not in index and "Unlisted" not in index and "test menu" not in index
    assert eid not in c.get(base + "sitemap.xml").text
    detail = c.get(base + path[1:]).text
    for token in [
        "noindex",
        "Unlisted",
        "目标值",
        "具备接受改值能力",
        "<svg",
        'target="_blank"',
        'id="clock"',
    ]:
        assert token in detail
    assert (
        detail.count('marker-start="url(#flow-') == 2
        and "中文A" in detail
        and "Test Link" in detail
    )
    assert "fonts.googleapis" not in detail and "language-mermaid" not in detail
    meta.update(expected_site_revision=rev(c), published_at="2024-01-01")
    assert c.write(url, meta, "patch").status_code == 422


def test_copy_link_base(auth):
    c = auth
    state = c.get("/api/knowledge").json()
    assert state["article_base_url"] == ""
    cfg = {k: state[k] for k in ("title", "description", "icp", "icon", "menu")}
    cfg["expected_site_revision"] = rev(c)
    for value in (
        "javascript:bad",
        "https://foo@host",
        "https://a.invalid/?p=1",
        "https://example.org:99999",
    ):
        assert (
            c.write("knowledge", cfg | {"article_base_url": value}, "put").status_code
            == 422
        )
    base = "https://example.org:444/blog"
    assert c.write(
        "knowledge", cfg | {"article_base_url": base + "/"}, "put"
    ).is_success
    assert c.get("/api/knowledge").json()["article_base_url"] == base
    cfg["expected_site_revision"] = rev(c)
    assert c.write("knowledge", cfg, "put").is_success
    assert c.get("/api/knowledge").json()["article_base_url"] == base
    cfg["expected_site_revision"] = rev(c)
    assert c.write("knowledge", cfg | {"article_base_url": ""}, "put").is_success
    assert c.get("/api/knowledge").json()["article_base_url"] == ""


def test_pin_order(auth):
    c = auth

    def titles():
        return [a["title"] for a in c.get("/api/knowledge").json()["articles"]]

    def update(eid, **kwargs):
        payload = dict(
            expected_site_revision=rev(c),
            status="published",
            category="",
            tags=[],
            **kwargs,
        )
        assert c.write("knowledge/articles/" + eid, payload, "patch").is_success

    ids = []
    for i, title in enumerate(["First", "Second", "Third"]):
        eid = upload(c, "articles", title + ".md", ("# " + title).encode()).json()[
            "entry_id"
        ]
        ids.append(eid)
        update(eid, published_at=f"202{i}-01-01T00:00:00Z", pinned=i < 2)
    update(ids[0])
    assert titles() == ["Second", "First", "Third"]
    update(ids[1], pinned=False)
    assert titles() == ["First", "Third", "Second"]
    update(ids[0], pinned=False)
    assert titles() == ["Third", "Second", "First"]


def test_cached_build_after_attachment_removal(auth, monkeypatch):
    c = auth
    eid = upload(c, "articles", "one.md", b"# One\n![pic](pic.png)").json()["entry_id"]
    path = f"articles/{eid}/assets"
    pic = upload(
        c, path, "pic.png", Path("contracts/forest.png").read_bytes(), "image/png"
    ).json()
    assert c.write(
        f"knowledge/articles/{eid}",
        {
            "status": "published",
            "category": "",
            "tags": [],
            "expected_site_revision": rev(c),
        },
        "patch",
    ).is_success

    def enqueue():
        return c.write("knowledge/builds", {"expected_site_revision": rev(c)}).json()[
            "build_id"
        ]

    def run(bid):
        assert Worker(c.repo).step()
        job = c.get("/api/builds/" + bid).json()
        assert job["status"] == "succeeded", job
        return job

    first = run(enqueue())
    queued = enqueue()
    assert c.write(
        "knowledge/" + path + "/delete",
        {"expected_site_revision": rev(c), "asset_ids": [pic["asset_id"]]},
    ).is_success

    def unexpected_encoding(*args, **kw):
        raise AssertionError("unchanged images should not be encoded again")

    monkeypatch.setattr("services.worker.images.webp", unexpected_encoding)
    frozen = run(queued)
    assert frozen["manifest"]["files"] == first["manifest"]["files"]
    cache = c.repo.root / "image-cache"
    assert len(list(cache.iterdir())) == 1
    current = run(enqueue())
    assert not list(cache.iterdir())
    original = "assets/images/" + pic["sha256"] + ".png"
    assert c.get(current["preview_url"] + original).status_code == 404
    for old in (first, frozen):
        assert c.get(old["preview_url"] + original).is_success


def test_build_progress(auth):
    from sqlalchemy import event

    c = auth
    eid = upload(c, "articles", "one.md", b"# Test").json()["entry_id"]
    assert upload(
        c,
        f"articles/{eid}/assets",
        "pic.png",
        Path("contracts/forest.png").read_bytes(),
        "image/png",
    ).is_success
    assert c.write(
        "knowledge/articles/" + eid,
        {
            "status": "published",
            "category": "",
            "tags": [],
            "expected_site_revision": rev(c),
        },
        "patch",
    ).is_success
    bid = c.write("knowledge/builds", {"expected_site_revision": rev(c)}).json()[
        "build_id"
    ]
    path = "/api/builds/" + bid
    assert c.get(path).json()["phase"] == "queued"
    phases = []

    @event.listens_for(c.repo.engine, "after_cursor_execute")
    def capture(conn, cursor, sql, params, context, many):
        if sql.startswith("UPDATE build_jobs SET") and "phase=?" in sql:
            phases.append(
                conn.exec_driver_sql(
                    "SELECT phase FROM build_jobs WHERE build_id=?", (bid,)
                ).scalar_one()
            )

    assert Worker(c.repo).step()
    assert c.get(path).json()["status"] == "succeeded"
    assert phases == [
        "preparing",
        "images:0:1",
        "images:1:1",
        "rendering",
        "verifying",
        "done",
    ]
