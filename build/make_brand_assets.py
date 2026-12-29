"""Rebuild AyChess logo, mark and Windows icon from the master brand image.

Usage:
    python build/make_brand_assets.py [path/to/master-logo.jpeg]

If no path is given, the script uses assets/branding/aychess-global-icon.jpeg
in this repository.
"""

from PIL import Image
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MASTER = os.path.join(ROOT, "assets", "branding", "aychess-global-icon.jpeg")
SRC = sys.argv[1] if len(sys.argv) > 1 else MASTER

os.makedirs(os.path.join(ROOT, "assets", "branding"), exist_ok=True)
os.makedirs(os.path.join(ROOT, "src", "frontend", "public", "branding"), exist_ok=True)

# Master copy, byte-for-byte unchanged
if os.path.abspath(SRC) != os.path.abspath(MASTER):
    shutil.copy2(SRC, MASTER)
print("master copied")

img = Image.open(SRC).convert("RGBA")
print("source size:", img.size)

# Full-logo PNG (never cropped, square aspect kept)
logo = img.resize((1024, 1024), Image.LANCZOS)
logo_paths = [
    os.path.join(ROOT, "assets", "branding", "aychess-logo.png"),
    os.path.join(ROOT, "assets", "aychess-logo.png"),
    os.path.join(ROOT, "src", "frontend", "public", "branding", "aychess-logo.png"),
]
for p in logo_paths:
    logo.save(p, "PNG", optimize=True)
    print("logo ->", p, os.path.getsize(p))

# Mark: same complete logo, scaled (symbol + wordmark both kept)
mark = img.resize((512, 512), Image.LANCZOS)
mark_paths = [
    os.path.join(ROOT, "assets", "branding", "aychess-mark.png"),
    os.path.join(ROOT, "src", "frontend", "public", "branding", "aychess-mark.png"),
]
for p in mark_paths:
    mark.save(p, "PNG", optimize=True)
    print("mark ->", p, os.path.getsize(p))

# Windows ICO, proportional full logo at every standard size
sizes = [16, 24, 32, 48, 64, 128, 256]
ico_path = os.path.join(ROOT, "assets", "aychess.ico")
img.save(ico_path, format="ICO", sizes=[(s, s) for s in sizes])
print("ico ->", ico_path, os.path.getsize(ico_path))

check = Image.open(ico_path)
print("ico embedded sizes:", sorted(check.info.get("sizes", [])))
print("DONE")
