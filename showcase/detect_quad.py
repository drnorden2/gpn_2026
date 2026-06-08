#!/usr/bin/env python3
"""Detect the screen quad (TL, TR, BR, BL) in a Compaq Portable III hardware photo.

Prints the four corner coordinates ready to paste into render_composite.py's
DEFAULT_QUAD.  Works by finding the largest dark rectangle in the image.

  /usr/bin/python3 showcase/detect_quad.py showcase/build/compaq_photo.jpg
"""
import sys
import numpy as np
from PIL import Image


def detect_quad(path, dark_thresh=60, preview=False):
    img = Image.open(path).convert("RGB")
    arr = np.asarray(img, np.uint8)
    # Screen is the large dark region — luma below threshold
    luma = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2])
    dark = (luma < dark_thresh).astype(np.uint8)

    H, W = dark.shape
    # Scan for bounding box of the dominant dark blob in the centre half of the image
    cx0, cx1 = W // 4, 3 * W // 4
    cy0, cy1 = H // 8, 7 * H // 8
    region = dark[cy0:cy1, cx0:cx1]
    ys, xs = np.where(region > 0)
    if len(xs) < 100:
        raise RuntimeError(f"no dark region found (thresh={dark_thresh}) — try lower value")

    x_min = int(xs.min()) + cx0
    x_max = int(xs.max()) + cx0
    y_min = int(ys.min()) + cy0
    y_max = int(ys.max()) + cy0

    tl = (x_min, y_min)
    tr = (x_max, y_min)
    br = (x_max, y_max)
    bl = (x_min, y_max)

    print(f"Detected screen quad in {path}:")
    print(f"  TL={tl}  TR={tr}  BR={br}  BL={bl}")
    print()
    print("Paste into render_composite.py DEFAULT_QUAD:")
    print(f"DEFAULT_QUAD = [{tl}, {tr}, {br}, {bl}]")

    if preview:
        from PIL import ImageDraw
        out = img.copy()
        draw = ImageDraw.Draw(out)
        pts = [tl, tr, br, bl, tl]
        draw.line(pts, fill=(255, 64, 0), width=4)
        out_path = path.replace(".jpg", "_quad.jpg").replace(".png", "_quad.png")
        out.save(out_path)
        print(f"\nSaved preview to {out_path}")

    return [tl, tr, br, bl]


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "showcase/build/compaq_photo.jpg"
    preview = "--preview" in sys.argv
    detect_quad(path, preview=preview)
