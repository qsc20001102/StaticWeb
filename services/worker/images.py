"""Build-only display images. The snapshot and the original media stay immutable."""

import json
import logging
import re
from collections.abc import Callable
from functools import partial
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, __version__, features

from services.common.db import sha
from services.common.media import favicon

logger = logging.getLogger(__name__)
# Bump when the resizing, colour detection or encoding rules change.
RECIPE = f"v1:{__version__}:{features.version('webp')}"


def prune_cache(cache: Path, used: set[str]) -> None:
    # Only the serial Worker owns this directory. Never walk the media or builds.
    try:
        if cache.is_symlink() or not cache.is_dir():
            return
        for path in cache.iterdir():
            if path.name not in used and re.fullmatch(
                r"[0-9a-f]{64}\.(img|tmp)", path.name
            ):
                path.unlink(missing_ok=True)
    except OSError:
        logger.warning("无法清理旧图片缓存")


def cached(
    cache: Path | None, used: set[str], digest: str, kind: str, create: Callable
):
    """One atomic file per input and recipe, including results with no smaller variant."""
    if cache is None:
        return create()
    key = sha(f"{RECIPE}:{kind}:{digest}")
    path = cache / (key + ".img")
    used.add(path.name)
    try:
        if cache.is_symlink() or path.is_symlink():
            return create()
        # Bind the dimensions, labels and bytes to this source before using them.
        with path.open("rb") as src:
            checksum = src.read(32)
            header = src.readline(4096)
            payload = src.read()
        h = sha256(key.encode() + header)
        h.update(payload)
        if h.digest() == checksum:
            info, sizes = json.loads(header)
            stream = BytesIO(payload)
            return info, [(label, stream.read(size)) for label, size in sizes]
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError):
        logger.warning("无法读取图片缓存，将重新生成")

    info, parts = create()
    header = (
        json.dumps([info, [(label, len(data)) for label, data in parts]]).encode()
        + b"\n"
    )
    h = sha256(key.encode() + header)
    for _, data in parts:
        h.update(data)
    temp = path.with_suffix(".tmp")
    try:
        cache.mkdir(exist_ok=True)
        temp.unlink(missing_ok=True)
        with temp.open("xb") as dst:
            dst.write(h.digest())
            dst.write(header)
            for _, data in parts:
                dst.write(data)
        temp.replace(path)
    except OSError:
        logger.warning("无法写入图片缓存，本次构建继续")
    return info, parts


def graphic(image: Image.Image) -> bool:
    # Flat colours shared across a screen capture or diagram are rare in photos.
    sample = image.resize((128, 128), Image.Resampling.NEAREST)
    colors = sample.getcolors(128 * 128)
    return len(colors) <= 512 or sum(n for n, _ in colors if n >= 64) > 4096


def webp(image: Image.Image, *, lossless=False, quality=84) -> bytes:
    out = BytesIO()
    image.save(out, format="WEBP", lossless=lossless, quality=quality, method=4)
    return out.getvalue()


def variants(image: Image.Image, original_size: int):
    # Bound both dimensions, including exceptionally tall phone screenshots.
    wide = min(image.width, 1600, max(1, 8192 * image.width // image.height))
    if image.height > 8192 * image.width:
        return  # No WebP size can represent this aspect ratio within our limit.
    lossless = graphic(image)
    for width in sorted({min(wide, w) for w in (480, 960, 1600)}):
        height = max(1, round(image.height * width / image.width))
        size = (width, height)
        small = (
            image
            if size == image.size
            else image.resize(size, Image.Resampling.LANCZOS)
        )
        data = webp(small, lossless=lossless)
        if len(data) < original_size:
            yield width, data


def make_icon(path, shape):
    parts = [("site-favicon", favicon(path, shape))]
    with Image.open(path) as im:
        side = min(96, im.width, im.height)
        thumb = ImageOps.fit(im, (side, side), method=Image.Resampling.LANCZOS)
        data = webp(thumb, lossless=graphic(thumb), quality=90)
        if len(data) < path.stat().st_size:
            parts.append(("site-logo", data))
    return {}, parts


def make_picture(path):
    with Image.open(path) as im:
        return {"width": im.width, "height": im.height}, list(
            variants(im, path.stat().st_size)
        )


def prepare_images(
    snapshot: dict,
    objects: Path,
    progress: Callable[[int, int], None] | None = None,
    *,
    cache: Path | None = None,
) -> set[str]:
    used = set()
    site = snapshot.get("knowledge")
    if not site:
        return used
    sources = {a["asset_id"]: a for a in snapshot["assets"]}
    generated = {}

    def add(key, data, mime="image/webp"):
        digest = sha(data)
        key = key or "display-" + digest
        if key not in generated:
            (objects / digest).write_bytes(data)
            generated[key] = {"asset_id": key, "sha256": digest, "mime_type": mime}
        return key

    icon = site.get("icon")
    if icon:
        digest = sources[icon]["sha256"]
        shape = site.get("icon_shape", "square")
        _, parts = cached(
            cache,
            used,
            digest,
            "icon:" + shape,
            partial(make_icon, objects / digest, shape),
        )
        for key, data in parts:
            add(key, data, "image/png" if key == "site-favicon" else "image/webp")

    # Only consider the article files and covers already admitted to this build.
    ids = set()
    for article in site["articles"]:
        if article.get("cover"):
            ids.add(article["cover"])
        ids.update(
            f["asset_id"]
            for f in article["files"]
            if f["mime_type"].startswith("image/")
        )
    by_digest = {}
    site["pictures"] = {}
    if progress and ids:
        progress(0, len(ids))
    for done, key in enumerate(sorted(ids), start=1):
        digest = sources[key]["sha256"]
        if digest not in by_digest:
            info, parts = cached(
                cache, used, digest, "picture", partial(make_picture, objects / digest)
            )
            by_digest[digest] = {
                **info,
                "choices": [{"width": w, "id": add(None, data)} for w, data in parts],
            }
        site["pictures"][key] = by_digest[digest]
        if progress:
            progress(done, len(ids))
    snapshot["assets"].extend(generated.values())
    return used
