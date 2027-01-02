from io import BytesIO

from PIL import Image

from services.common.db import sha
from services.worker import images
from services.worker.images import prepare_images, variants


def test_graphics_and_limits():
    diagram = Image.new("RGBA", (340, 128), (255, 255, 255, 255))
    diagram.paste((17, 90, 80, 120), (5, 5, 20, 20))
    [(width, data)] = variants(diagram, 10000)
    assert width == diagram.width
    with Image.open(BytesIO(data)) as decoded:
        assert decoded.format == "WEBP"
        assert decoded.tobytes() == diagram.tobytes()
    assert not list(variants(diagram, len(data)))
    assert not list(variants(Image.new("RGB", (1, 20000)), 50000))


def test_reuse_between_cover_and_body(tmp_path):
    buf = BytesIO()
    Image.new("RGB", (1800, 600), "cyan").save(buf, "PNG")
    digest = sha(buf.getvalue())
    (tmp_path / digest).write_bytes(buf.getvalue())
    assets = [
        {"asset_id": key, "sha256": digest, "mime_type": "image/png"}
        for key in ("cover", "body")
    ]
    site = {"articles": [{"cover": "cover", "files": [assets[1]]}]}
    prepare_images({"assets": assets, "knowledge": site}, tmp_path)
    assert (tmp_path / digest).read_bytes() == buf.getvalue()
    assert len(assets) == 5
    pictures = site["pictures"]
    assert pictures["body"] == pictures["cover"]
    assert [c["width"] for c in pictures["body"]["choices"]] == [480, 960, 1600]


def test_incremental_images(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    calls = []
    original = images.webp

    def encode(image, **kw):
        calls.append(image.size)
        return original(image, **kw)

    monkeypatch.setattr(images, "webp", encode)

    def build(name, colors, shape="square"):
        objects = tmp_path / name
        objects.mkdir()
        files = []
        for i, color in enumerate(colors):
            buf = BytesIO()
            Image.new("RGB", (320, 200), color).save(buf, "PNG")
            digest = sha(buf.getvalue())
            (objects / digest).write_bytes(buf.getvalue())
            files.append(
                {"asset_id": str(i), "sha256": digest, "mime_type": "image/png"}
            )
        site = {
            "articles": [{"files": files}],
            "icon": "0" if colors else None,
            "icon_shape": shape,
        }
        snap = {"knowledge": site, "assets": files.copy()}
        calls.clear()
        used = prepare_images(snap, objects, cache=cache)
        images.prune_cache(cache, used)
        return snap, {p.name: p.read_bytes() for p in objects.iterdir()}

    first = build("first", ["red"])
    assert calls == [(96, 96), (320, 200)]
    assert build("repeat", ["red"]) == first
    assert not calls
    build("added", ["red", "blue", "red"])
    assert calls == [(320, 200)]
    assert build("removed", ["red"]) == first
    assert not calls
    assert build("shape", ["red"], "circle") != first
    assert calls == [(96, 96)]
    for path in cache.iterdir():
        path.write_bytes(b"corrupt")
    assert build("repaired", ["red"]) == first
    assert calls == [(96, 96), (320, 200)]
    monkeypatch.setattr(images, "RECIPE", "next-recipe")
    assert build("new-recipe", ["red"]) == first
    assert calls == [(96, 96), (320, 200)]
    assert build("empty", [])[1] == {}
    assert not list(cache.iterdir())
    assert not calls
    cache = tmp_path / "not-a-directory"
    cache.write_bytes(b"keep")
    assert build("unavailable", ["red"]) == first
    assert cache.read_bytes() == b"keep"
