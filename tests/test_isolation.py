import pytest


def test_backup(auth, tmp_path, separate_volume):
    from fastapi.testclient import TestClient

    from services.api.main import create
    from services.worker.backup import backup, restore
    from services.worker.run import Worker
    from tests.test_release import publish

    c = auth
    w = Worker(c.repo)
    w.recover()
    c.write("pages", {"name": "home", "slug": "home"})
    first = publish(c, w)
    base = tmp_path.parent / (tmp_path.name + "-backup")
    backup(w, base)
    dest = tmp_path.parent / (tmp_path.name + "-restore")
    other = restore(base, dest, separate_volume / (tmp_path.name + "-fresh"))
    assert other.current() == first
    with pytest.raises(FileExistsError):
        restore(base, dest)
    with TestClient(create(other.repo), base_url="http://localhost") as client:
        client.headers.update(
            {
                "origin": "http://localhost",
                "x-csrf-token": client.get("/api/auth/session").json()["csrf_token"],
            }
        )
        client.headers["x-csrf-token"] = client.post(
            "/api/auth/login", json={"username": "owner", "password": c.password}
        ).json()["csrf_token"]
        import uuid

        client.write = lambda path, obj, key=None: client.post(
            "/api/" + path,
            json=obj,
            headers={"Idempotency-Key": key or uuid.uuid4().hex},
        )
        assert publish(client, other, first) != first


def test_corrupt(auth):
    from services.worker.run import Worker

    w = Worker(auth.repo)
    w.recover()
    link = w.public / "current"
    link.unlink()
    link.symlink_to("release-missing", target_is_directory=True)
    w.recover()
    assert auth.get("/api/diagnostics").json()["problem"]
    assert link.is_symlink()


def test_storage_and_timeout(auth, monkeypatch):
    from services.worker.run import Worker
    from tests.test_build import enqueue

    c = auth
    w = Worker(c.repo)
    w.recover()
    c.write("pages", {"name": "first", "slug": "first"})
    w.timeout = 0.0001
    a = enqueue(c)
    w.step()
    assert c.get("/api/builds/" + a).json()["error"] == "渲染超时"
    b = enqueue(c)

    def fail(_):
        raise OSError(28, "full")

    monkeypatch.setattr(w, "build", fail)
    w.step()
    assert c.get("/api/builds/" + b).json()["error"] == "磁盘空间不足"
    assert w.current() is None
