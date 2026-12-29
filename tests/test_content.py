from pathlib import Path

import pytest

from services.worker.run import Worker
from tests.test_build import enqueue


def create_entry(c, slug, collection="articles", status="published"):
    r = c.write(
        "entries",
        {
            "collection": collection,
            "slug": slug,
            "title": slug,
            "summary": "intro",
            "body": "<script>alert(0)</script><p>故事</p>",
            "status": status,
            "published_at": "2020-01-01T00:00:00Z",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_article(auth):
    c = auth
    c.write("pages", {"name": "home", "slug": "home"})
    create_entry(c, "draft-only", status="draft")
    create_entry(c, "visible")
    bid = enqueue(c)
    w = Worker(c.repo)
    w.step()
    b = c.get("/api/builds/" + bid).json()
    assert b["status"] == "succeeded", b["error"]
    assert "draft-only" not in str(b)
    body = c.get(b["preview_url"] + "articles/visible/").text
    assert "故事" in body and "alert(" not in body
    c.write("pages", {"name": "duplicate", "slug": "articles"})
    assert (
        c.write(
            "builds",
            {"expected_site_revision": c.get("/api/site").json()["site_revision"]},
        ).status_code
        == 409
    )


def test_replace(auth):
    import base64

    from services.common.validate import read

    c = auth
    a = c.write(
        "assets",
        files={
            "file": ("x.png", Path("contracts/forest.png").read_bytes(), "image/png")
        },
    ).json()
    aid = a["asset_id"]
    img = base64.b64decode(read("fixtures/site.json")["assets"][0]["base64"])
    r = c.write(
        "assets/" + aid, method="put", files={"file": ("b.png", img, "image/png")}
    )
    assert r.status_code == 200, r.text
    assert a["sha256"] != r.json()["sha256"] and (c.repo.media / a["sha256"]).exists()
    assert c.delete("/api/assets/" + aid).status_code == 200
    assert c.get("/api/assets/" + aid + "/content").status_code == 404


@pytest.mark.parametrize("count", [0, 1, 10, 11, 30])
def test_pages(auth, count):
    c = auth
    c.write("pages", {"name": "home", "slug": "home"})
    assert (
        c.write(
            "collections", {"title": "作品", "slug": "works", "fields": []}
        ).status_code
        == 201
    )
    entries = [create_entry(c, "work-" + str(i), "works") for i in range(count)]
    bid = enqueue(c)
    Worker(c.repo).step()
    b = c.get("/api/builds/" + bid).json()
    assert b["status"] == "succeeded", b["error"]
    routes = b["manifest"]["routes"]
    assert len(routes) == 1 + count + max(1, (count + 9) // 10)
    listing = c.get(b["preview_url"] + "works/").text
    for e in sorted(entries, key=lambda x: x["entry_id"], reverse=True)[:10]:
        assert e["slug"] + "/" in listing
    assert ("/works/page/2/" in routes) == (count > 10)
