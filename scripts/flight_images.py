"""Regenerate the checked-in responsive WebP variants when theme artwork changes."""

from pathlib import Path

from PIL import Image

from services.worker.images import webp


def main():
    root = Path(__file__).resolve().parents[1] / "packages/renderer/flight"
    for name, widths in (("sky", (1080,)), ("icons", (416, 768)), ("pig", (384, 960))):
        with Image.open(root / f"{name}.webp") as image:
            for width in widths:
                height = round(width * image.height / image.width)
                small = image.resize((width, height), Image.Resampling.LANCZOS)
                encoded = webp(small, quality=90 if name != "sky" else 85)
                (root / f"{name}-{width}.webp").write_bytes(encoded)


if __name__ == "__main__":
    main()
