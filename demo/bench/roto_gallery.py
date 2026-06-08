#!/usr/bin/env /usr/bin/python3
"""Render a folder of stills through the ROTOSCOPE style (convert `roto` profile)
in the amber/plasma look -- the "Take On Me" / Matrix-video aesthetic -- so you can
flip through them. Each output is the FAITHFUL 640x400 box render (exactly what the
Compaq would show), amber-tinted, upscaled 2x for comfortable viewing.

  /usr/bin/python3 roto_gallery.py [SRC_DIR] [PROFILE]
  defaults: images   roto      (also nice: objdither = roto + tonal dither)

Output: roto_gallery/<NNN>_<class>.png  (one per image, ordered for flipping).
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))            # demo/ -> convert pipeline
from convert import run, PROFILES               # noqa: E402
from convert.pack import preview_gray            # noqa: E402

SRC = HERE / (sys.argv[1] if len(sys.argv) > 1 else "images")
PROFILE = sys.argv[2] if len(sys.argv) > 2 else "roto"
OUT = HERE / "roto_gallery"
SCALE = 2                                        # 640x400 -> 1280x800, crisp


def amber(gray):                                 # (h,w) 0/255 -> amber-on-black RGB
    g2 = (gray.astype(np.uint16) * 191 // 255).astype(np.uint8)
    return np.dstack([gray, g2, np.zeros_like(gray)])


def class_names():
    f = HERE / "labels.json"
    if not f.exists():
        return {}
    return json.loads(f.read_text())["labels"]


def safe(name):
    return "".join(c if c.isalnum() else "_" for c in name).strip("_").lower()


def main():
    if PROFILE not in PROFILES:
        sys.exit(f"unknown profile {PROFILE!r}; have {sorted(PROFILES)}")
    srcs = sorted(SRC.glob("*.jpg")) + sorted(SRC.glob("*.png"))
    if not srcs:
        sys.exit(f"no .jpg/.png in {SRC}")
    OUT.mkdir(exist_ok=True)
    labels = class_names()
    print(f"rendering {len(srcs)} images x {PROFILE} -> {OUT.name}/")
    for i, p in enumerate(srcs):
        b = run(str(p), PROFILES[PROFILE])               # (100,160) {0,1}
        rgb = amber(preview_gray(b))                     # faithful 640x400, amber
        img = Image.fromarray(rgb).resize(
            (rgb.shape[1] * SCALE, rgb.shape[0] * SCALE), Image.NEAREST)
        cls = safe(labels.get(p.stem, "")) or "image"
        img.save(OUT / f"{i:03d}_{cls}.png")
        if (i + 1) % 20 == 0:
            print(f"  {i + 1}/{len(srcs)}")
    print(f"done -> {OUT}  (flip through with Preview / arrow keys)")


if __name__ == "__main__":
    main()
