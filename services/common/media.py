import io
import os
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageOps

from .db import Error, sha, uid


def normalize(repo, name, mime, data, alt):
    if len(data) > repo.limit:
        raise Error(413, "UPLOAD_LIMIT", "文件过大")
    ext = Path(name).suffix.lower()
    fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}.get(ext)
    if (
        not fmt
        or mime != "image/" + fmt.lower()
        or "/" in name
        or "\\" in name
        or ".." in name
        or len(alt) > 300
    ):
        raise Error(422, "INVALID_UPLOAD", "请上传 PNG、JPEG 或 WebP 图片")
    try:
        with Image.open(io.BytesIO(data)) as img:
            if (
                img.format != fmt
                or img.width * img.height > 24000000
                or getattr(img, "n_frames", 1) != 1
            ):
                raise ValueError
            out = io.BytesIO()
            clean = ImageOps.exif_transpose(img).convert(
                "RGB" if fmt == "JPEG" else "RGBA"
            )
            clean.info.clear()
            clean.save(out, format=fmt, quality=92)
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError):
        raise Error(422, "INVALID_IMAGE", "图片无效、过大或包含动画") from None
    buf = out.getvalue()
    return store(repo, buf, mime, alt, clean.width, clean.height)


def store(repo, buf, mime, alt, width=0, height=0):
    digest = sha(buf)
    dest = repo.media / digest
    if not dest.exists():
        temp = repo.media / uid()
        try:
            temp.write_bytes(buf)
            os.replace(temp, dest)
        finally:
            temp.unlink(missing_ok=True)
    return {
        "sha256": digest,
        "mime_type": mime,
        "bytes": len(buf),
        "width": width,
        "height": height,
        "alt": alt,
    }


def favicon(source: Path, shape: str) -> bytes:
    """Match the header's centered square crop and preserve original transparency."""
    with Image.open(source) as image:
        icon = ImageOps.fit(
            image.convert("RGBA"), (64, 64), method=Image.Resampling.LANCZOS
        )
    if shape in ("rounded", "circle"):
        mask = Image.new("L", (256, 256))
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle(
            (0, 0, 255, 255), radius=128 if shape == "circle" else 61, fill=255
        )
        alpha = mask.resize(icon.size, Image.Resampling.LANCZOS)
        icon.putalpha(ImageChops.multiply(icon.getchannel("A"), alpha))
    out = io.BytesIO()
    icon.save(out, format="PNG")
    return out.getvalue()
