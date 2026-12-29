import pytest

from services.worker.run import Worker
from tests.test_build import enqueue
from tests.test_release import publish


@pytest.mark.parametrize("point", ["copy", "before", "after", "committed"])
def test_crash(auth, point, separate_volume):
    c = auth
    w = Worker(c.repo)
    w.recover()
    c.write("pages", {"name": "home", "slug": "home"})
    a = publish(c, w)
    bid = enqueue(c)
    w.step()
    b = c.get("/api/builds/" + bid).json()
    op = c.write(
        "releases",
        {
            "build_id": bid,
            "manifest_hash": b["manifest_hash"],
            "expected_current": a,
            "confirm": True,
        },
    ).json()["operation_id"]
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, "-m", "tests.kill_worker", str(c.repo.root), point],
        timeout=15,
        check=False,
    )
    assert proc.returncode == 87
    w = Worker(c.repo)
    w.recover()
    w.recover()
    assert w.current() == c.get("/api/releases").json()["current"]
    assert (w.current() == a) == (point in ["copy", "before"])
    with c.repo.tx() as t:
        assert len(t.rows("SELECT * FROM audit WHERE operation_id=?", op)) == int(
            point in ["after", "committed"]
        )
