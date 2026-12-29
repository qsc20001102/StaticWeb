import io
import zipfile

from services.worker.run import Worker
from tests.test_build import enqueue


def publish(c, w, current=None):
    bid = enqueue(c)
    w.step()
    b = c.get("/api/builds/" + bid).json()
    body = {
        "build_id": bid,
        "manifest_hash": b["manifest_hash"],
        "expected_current": current,
        "confirm": True,
    }
    op = c.write("releases", body, key=bid)
    assert op.status_code == 202, op.text
    w.step()
    assert c.write("releases", body, key=bid).json() == op.json()
    state = c.get("/api/operations/" + op.json()["operation_id"]).json()
    assert state["status"] == "succeeded", state
    return state["target_id"]


def test_release(auth):
    c = auth
    w = Worker(c.repo)
    w.recover()
    p = c.write("pages", {"name": "first", "slug": "home"}).json()
    a = publish(c, w)
    html = (w.public / "current/index.html").read_bytes()
    c.write(
        "pages/" + p["page_id"],
        {"name": "second", "expected_site_revision": p["site_revision"]},
        "patch",
    )
    b = publish(c, w, a)
    assert b != a
    assert html != (w.public / "current/index.html").read_bytes()
    assert (
        c.write(
            "releases/" + a + "/rollback", {"confirm": True, "expected_current": a}
        ).status_code
        == 409
    )
    c.write("releases/" + a + "/rollback", {"confirm": True, "expected_current": b})
    w.step()
    assert html == (w.public / "current/index.html").read_bytes()
    r = c.write("releases/" + a + "/exports", {})
    w.step()
    state = c.get("/api/operations/" + r.json()["operation_id"]).json()
    data = c.get(state["download_url"])
    with zipfile.ZipFile(io.BytesIO(data.content)) as z:
        assert z.read("index.html") == html
        assert len(z.namelist()) == 4
        assert "manifest.json" not in z.namelist()
    assert c.get("/api/releases").json()["current"] == a

    assert (
        c.write(
            "releases/" + a + "/delete", {"confirm": True, "expected_current": a}
        ).status_code
        == 409
    )
    assert (
        c.write(
            "releases/" + b + "/delete", {"confirm": True, "expected_current": a}
        ).status_code
        == 202
    )
    w.step()
    assert not (w.public / b).exists() and w.current() == a
