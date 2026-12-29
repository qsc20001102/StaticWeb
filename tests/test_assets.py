import re
from pathlib import Path

from services.worker.run import Worker
from tests.test_release import publish


def test_public_pool(auth):
    c = auth
    w = Worker(c.repo)
    w.recover()
    item = c.write(
        "assets",
        files={
            "file": ("x.png", Path("contracts/forest.png").read_bytes(), "image/png")
        },
    ).json()
    page = c.write("pages", {"name": "first", "slug": "home"}).json()
    doc = page["document"]
    doc["root"]["children"] = [
        {
            "id": "photo",
            "type": "Image",
            "classes": [],
            "props": {"asset_id": item["asset_id"], "alt": "forest"},
            "style_overrides": {},
            "children": [],
        }
    ]
    path = "pages/" + page["page_id"] + "/document"
    c.write(path, {"document": doc, "expected_revision_no": 1}, "put")
    assert not (w.public / "assets").exists()
    a = publish(c, w)
    old = (w.public / "current/index.html").read_text(encoding="utf8")
    doc["root"]["children"] = []
    c.write(path, {"document": doc, "expected_revision_no": 2}, "put")
    b = publish(c, w, a)
    for name in re.findall(r'\./(assets/[^"]+)', old):
        assert (w.public / name).is_file()
    assert item["sha256"] in old
    assert "img" not in (w.public / "current/index.html").read_text(encoding="utf8")
    c.write("releases/" + a + "/rollback", {"expected_current": b, "confirm": True})
    w.step()
    assert w.current() == a
