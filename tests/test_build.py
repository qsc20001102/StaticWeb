import threading
import time
from pathlib import Path

import pytest

from services.worker.run import Worker, check_output


def enqueue(c):
    rev = c.get("/api/site").json()["site_revision"]
    result = c.write("builds", {"expected_site_revision": rev})
    assert result.status_code == 202, result.text
    return result.json()["build_id"]


def test_freeze(auth):
    c = auth
    asset = c.write(
        "assets",
        files={
            "file": ("p.png", Path("contracts/forest.png").read_bytes(), "image/png")
        },
    ).json()
    p = c.write("pages", {"name": "first", "slug": "home"}).json()
    d = p["document"]
    d["root"]["children"] = [
        {
            "id": "image",
            "type": "Image",
            "props": {"asset_id": asset["asset_id"], "alt": "original"},
            "classes": [],
            "style_overrides": {},
            "children": [],
        }
    ]
    path = "pages/" + p["page_id"] + "/document"
    assert (
        c.write(path, {"document": d, "expected_revision_no": 1}, "put").status_code
        == 200
    )
    bid = enqueue(c)
    d["root"]["children"] = []
    assert (
        c.write(path, {"document": d, "expected_revision_no": 2}, "put").status_code
        == 200
    )
    assert c.write("builds", {"expected_site_revision": 1}).status_code == 409
    with c.repo.tx(True) as t:
        t.update("assets", "asset_id=?", asset["asset_id"], sha256="a" * 64)
    w = Worker(c.repo)
    assert w.step()
    b = c.get("/api/builds/" + bid).json()
    assert b["status"] == "succeeded", b
    r = c.get(b["preview_url"])
    assert "original" in r.text and asset["sha256"] in r.text
    assert "sandbox" in r.headers["content-security-policy"]
    assert c.get(b["preview_url"] + "%2e%2e%2fmanifest.json").status_code == 404
    assert c.get("/api/site").json()["current"] is None
    c.post("/api/auth/logout")
    assert c.get(b["preview_url"]).status_code == 401


def test_worker_lock(auth):
    c = auth
    c.write("pages", {"name": "first", "slug": "home"})
    bid = enqueue(c)
    worker = Worker(c.repo)
    with c.repo.tx(True):
        thread = threading.Thread(target=worker.step)
        thread.start()
        time.sleep(0.72)
    thread.join(10)
    assert c.get("/api/builds/" + bid).json()["status"] == "succeeded"
    assert not worker.step()
    with pytest.raises(ValueError):
        check_output(b'{"protocol_version":2}', c.repo.root)
    with pytest.raises(ValueError):
        check_output(b'{"protocol_version":1,"files":["../a"]}', c.repo.root)


def test_missing_link(auth):
    c = auth
    p = c.write("pages", {"name": "first", "slug": "home"}).json()
    d = p["document"]
    d["root"]["children"] = [
        {
            "id": "bad",
            "type": "Link",
            "props": {"href": "/absent/", "variant": "plain", "text": "bad"},
            "classes": [],
            "style_overrides": {},
            "children": [],
        }
    ]
    c.write(
        "pages/" + p["page_id"] + "/document",
        {"document": d, "expected_revision_no": 1},
        "put",
    )
    bid = enqueue(c)
    Worker(c.repo).step()
    assert c.get("/api/builds/" + bid).json()["status"] == "failed"
    assert c.get("/api/previews/" + bid + "/").status_code == 404
