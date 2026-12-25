#!/usr/bin/env python3
"""Add new photos to index.html.

    python3 add_photos.py                 uses ~/Desktop/sillyphotos.xyz
    python3 add_photos.py some/folder     uses another folder

For every photo in the folder that isn't on the site yet, this makes a small
web copy in photos/ and adds a block to the end of the Photos section. It never
changes your original scans or anything you've already written.

A photo counts as "already on the site" if photos/ has a file with its name.
"""
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

SITE = Path(__file__).resolve().parent
PAGE = SITE / "index.html"
PHOTOS = SITE / "photos"
SCANS = Path.home() / "Desktop" / "sillyphotos.xyz"
MARKER = "<!-- new photos go above this line -->"
TYPES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic"}
MAX_SIDE = 1600
QUALITY = 82
SRGB = "/System/Library/ColorSync/Profiles/sRGB Profile.icc"


def web_name(path):
    return re.sub(r"[^a-z0-9_-]+", "-", path.stem.lower()).strip("-") + ".jpg"


def shrink(src, dst):
    """Save a web-sized JPEG of src at dst."""
    if shutil.which("sips"):  # built into every Mac
        info = subprocess.run(
            ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(src)],
            check=True, capture_output=True, text=True).stdout
        longest = max(int(n) for n in re.findall(r"pixel(?:Width|Height): (\d+)", info))
        cmd = ["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(QUALITY)]
        if Path(SRGB).exists():
            cmd += ["-m", SRGB]
        if longest > MAX_SIDE:
            cmd += ["-Z", str(MAX_SIDE)]
        subprocess.run(cmd + [str(src), "--out", str(dst)], check=True, capture_output=True)
    else:  # not on a Mac: needs "pip install pillow"
        import io
        from PIL import Image, ImageCms, ImageOps
        im = ImageOps.exif_transpose(Image.open(src))
        icc = im.info.get("icc_profile")
        im = im.convert("RGB")
        if icc:
            im = ImageCms.profileToProfile(
                im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"))
        im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        im.info = {}
        im.save(dst, "JPEG", quality=QUALITY, progressive=True)


def orientation(exif):
    """Read the rotation tag (1 to 8) from a JPEG's Exif segment."""
    tiff = exif[6:]
    end = "<" if tiff[:2] == b"II" else ">"
    start = struct.unpack(end + "I", tiff[4:8])[0]
    count = struct.unpack(end + "H", tiff[start:start + 2])[0]
    for i in range(count):
        entry = tiff[start + 2 + i * 12:start + 14 + i * 12]
        if struct.unpack(end + "H", entry[:2])[0] == 0x0112:
            return struct.unpack(end + "H", entry[8:10])[0]
    return 1


def clean(path):
    """Remove metadata such as location, keep the rotation, return (width, height)."""
    data = path.read_bytes()
    out, pos, turn, size = [], 2, 1, None
    while size is None or data[pos + 1] != 0xDA:
        marker = data[pos + 1]
        length = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        segment = data[pos:pos + 2 + length]
        if marker == 0xE1 and segment[4:10] == b"Exif\0\0":
            turn = orientation(segment[4:])
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", segment[5:9])
            size = (width, height)
        if marker not in (0xE1, 0xED, 0xFE):  # Exif/XMP, Photoshop data, comments
            out.append(segment)
        pos += 2 + length
    head = b"\xff\xd8"
    if 2 <= turn <= 8:
        head += (b"\xff\xe1\x00\x22Exif\0\0MM\x00\x2a\x00\x00\x00\x08\x00\x01"
                 b"\x01\x12\x00\x03\x00\x00\x00\x01" + struct.pack(">H", turn) + b"\0\0\0\0\0\0")
    path.write_bytes(head + b"".join(out) + data[pos:])
    return size[::-1] if turn >= 5 else size


def main():
    scans = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else SCANS
    if not scans.is_dir():
        sys.exit(f"Can't find the folder {scans}")
    page = PAGE.read_text(encoding="utf-8")
    if page.count(MARKER) != 1:
        sys.exit(f"index.html needs this line once, after the last photo:\n{MARKER}")

    new = {}
    for src in sorted(scans.iterdir()):
        if src.suffix.lower() not in TYPES or src.name.startswith("."):
            continue
        name = web_name(src)
        if (PHOTOS / name).exists():
            continue
        if name in new:
            sys.exit(f"{src.name} and {new[name].name} would get the same name. Rename one.")
        new[name] = src
    if not new:
        print("No new photos. If you expected some, check that their names aren't already in photos/")
        return

    number = max([int(n) for n in re.findall(r'id="p(\d+)"', page)], default=0)
    blocks = ""
    with tempfile.TemporaryDirectory() as tmp:
        for name, src in new.items():
            small = Path(tmp) / name
            shrink(src, small)
            width, height = clean(small)
            number += 1
            blocks += (
                f"<!-- photo {number}: {Path(name).stem} -->\n"
                f'<p class="photo" id="p{number}"><img src="photos/{name}" width="{width}" '
                f'height="{height}" alt="Film photograph {number}" loading="lazy">\n'
                f"Photo {number}. (silly description goes here)</p>\n\n")
            print(f"Photo {number}: {src.name}")
        for name in new:
            shutil.copyfile(Path(tmp) / name, PHOTOS / name)
    PAGE.write_text(page.replace(MARKER, blocks + MARKER), encoding="utf-8")
    print(f"\nAdded {len(new)}. Now write the descriptions in index.html, then commit and sync.")


if __name__ == "__main__":
    main()
