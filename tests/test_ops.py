import time

from services.worker.maintenance import maintain
from services.worker.run import Worker
from tests.test_release import publish


def test_retention(auth):
    w = Worker(auth.repo)
    w.recover()
    auth.write("pages", {"name": "home", "slug": "home"})
    a = publish(auth, w)
    orphan = w.public / "assets/images" / ("a" * 64 + ".png")
    orphan.parent.mkdir(exist_ok=True)
    orphan.write_bytes(b"orphan")
    t = time.time()
    maintain(w, t)
    maintain(w, t + 29 * 86400)
    assert orphan.exists()
    maintain(w, t + 31 * 86400)
    assert not orphan.exists()
    assert w.inspect(a)
    assert auth.get("/api/diagnostics").json()["public_bytes"] > 0


def test_daily(auth, monkeypatch, tmp_path):
    from services.worker.backup import restore
    from services.worker.maintenance import schedule

    monkeypatch.setenv("AUTO_BACKUP", "true")
    w = Worker(auth.repo)
    w.recover()
    auth.write("pages", {"name": "home", "slug": "home"})
    first = publish(auth, w)
    schedule(w)
    schedule(w)
    folders = list((w.repo.root / "backups").iterdir())
    assert len(folders) == 1
    assert auth.get("/api/diagnostics").json()["last_backup"]
    assert restore(folders[0], tmp_path / "fresh").current() == first


def test_version_window(auth, monkeypatch):
    monkeypatch.setenv("RELEASE_RETENTION", "1")
    w = Worker(auth.repo)
    w.recover()
    auth.write("pages", {"name": "home", "slug": "home"})
    a = publish(auth, w)
    b = publish(auth, w, a)
    c = publish(auth, w, b)
    monkeypatch.setenv("PINNED_RELEASES", a)
    maintain(w, time.time())
    assert w.inspect(a)
    monkeypatch.delenv("PINNED_RELEASES")
    task = auth.write("releases/" + a + "/exports", {}).json()
    maintain(w, time.time())
    assert w.inspect(a)
    w.step()
    assert (
        auth.get("/api/operations/" + task["operation_id"]).json()["status"]
        == "succeeded"
    )
    maintain(w, time.time() + 3 * 86400)
    assert not (w.public / a).exists()
    assert w.inspect(b) and w.current() == c
    assert len(auth.get("/api/releases").json()["items"]) == 2
