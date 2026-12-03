"""Optimise photos in images/<folder>/ and sync each house's `images` array in data.js.

Usage (from the repo root):  python tools/update_images.py
Requires Pillow:             pip install Pillow

- Resizes photos whose long side exceeds MAX_SIDE, re-encodes heavy JPEGs,
  and strips EXIF metadata (GPS, camera info) for privacy.
- Files already small enough are left untouched, so rerunning is safe.
- Rewrites `images: [...]` for every house in data.js from what is on disk
  (natural sort: 2.jpg before 10.jpg). Warns about folders without a house
  and houses without a folder.
"""
import io
import re
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "images"
DATA_JS = ROOT / "data.js"

MAX_SIDE = 1280          # px, long side
JPEG_QUALITY = 78
REENCODE_ABOVE = 200_000  # bytes: re-encode JPEGs heavier than this
EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def natural_key(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def optimise(path):
    """Shrink/clean one image in place. Returns (before, after) bytes, or None if untouched."""
    before = path.stat().st_size
    out_fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}[path.suffix.lower()]
    with Image.open(path) as im:
        wrong_type = im.format != out_fmt      # e.g. a WebP saved as .jpg
        has_exif = bool(im.info.get("exif"))
        too_big = max(im.size) > MAX_SIDE
        heavy = out_fmt == "JPEG" and before > REENCODE_ABOVE
        if not (too_big or has_exif or wrong_type or heavy):
            return None
        im = ImageOps.exif_transpose(im)  # keep orientation once EXIF is gone
        if too_big:
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        buf = io.BytesIO()
        if out_fmt == "JPEG":
            im.convert("RGB").save(buf, "JPEG", quality=JPEG_QUALITY,
                                   optimize=True, progressive=True)
        else:
            im.save(buf, out_fmt, optimize=True)
    data = buf.getvalue()
    must_write = too_big or has_exif or wrong_type
    if not must_write and len(data) > before * 0.9:
        return None  # saving <10%: keep the original rather than lose quality
    path.write_bytes(data)
    return before, len(data)


def main():
    folders = {}
    for d in sorted(p for p in IMAGES.iterdir() if p.is_dir()):
        files = sorted((f for f in d.iterdir() if f.suffix.lower() in EXTS),
                       key=lambda f: natural_key(f.name))
        for f in files:
            res = optimise(f)
            if res:
                print(f"  optimised {f.relative_to(ROOT)}: {res[0]//1024} KB -> {res[1]//1024} KB")
        folders[d.name] = [f.name for f in files]

    src = DATA_JS.read_text(encoding="utf-8")
    # Each house object: folder: "...", ... images: [ ... ]
    pattern = re.compile(r'(folder:\s*"([^"]+)"[\s\S]*?images:\s*)\[[^\]]*\]')
    seen = set()

    def repl(m):
        folder = m.group(2)
        seen.add(folder)
        names = folders.get(folder, [])
        if folder not in folders:
            print(f"  note: no folder images/{folder}/ yet")
        return m.group(1) + "[" + ", ".join(f'"{n}"' for n in names) + "]"

    new = pattern.sub(repl, src)
    for orphan in sorted(set(folders) - seen):
        print(f"  WARNING: images/{orphan}/ does not match any house 'folder' in data.js")
    if new != src:
        DATA_JS.write_text(new, encoding="utf-8")
        print("data.js updated.")
    else:
        print("data.js already up to date.")


if __name__ == "__main__":
    sys.exit(main())
