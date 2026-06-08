#!/usr/bin/env python3
"""Encode a source-frame folder into a box-pixel movie with GLOBAL tone
normalization (kills per-frame brightness pumping) + a static-dither profile
(kills motion boil), then PRINT the stability metrics so we can iterate.

  /usr/bin/python3 encode_stable.py [profile] [srcdir] [name] [black] [white] [gamma]
  defaults: vstable  source_frames  matrix_stable  0.10  0.82  1.0

Global tone: ONE fixed levels curve (black/white points, absolute luma in [0,1])
applied to EVERY frame identically => no brightness pumping. The white point is
set so a bright background clips clean to white while mid-tone subjects (faces)
stay in the dithered range. Tuned 0.10/0.82 for the Matrix white-room clip.
"""
import glob
import os
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image

from convert import PROFILES, pack, run
from convert.luma import to_gray
from convert.pack import preview_gray

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")


def amber(gray):
    g2 = (gray.astype(np.uint16) * 191 // 255).astype(np.uint8)
    return np.dstack([gray, g2, np.zeros_like(gray)])


def load_gray(fp, prof):
    im = Image.open(fp).convert("RGB")
    g = np.asarray(im, dtype=np.float64) / 255.0
    return to_gray(g, mode=prof.get("luma", "rec709"),
                   linear=prof.get("luma_linear", True), invert=prof.get("invert", False))


def main():
    profile = sys.argv[1] if len(sys.argv) > 1 else "vstable"
    srcdir = os.path.join(HERE, sys.argv[2] if len(sys.argv) > 2 else "source_frames")
    name = sys.argv[3] if len(sys.argv) > 3 else "matrix_stable"
    a = float(sys.argv[4]) if len(sys.argv) > 4 else 0.10
    b = float(sys.argv[5]) if len(sys.argv) > 5 else 0.82
    gam = float(sys.argv[6]) if len(sys.argv) > 6 else 1.0

    frames = sorted(glob.glob(os.path.join(srcdir, "f*.png")))
    if not frames:
        sys.exit(f"no f*.png frames in {srcdir}")
    prof = PROFILES[profile]
    os.makedirs(BUILD, exist_ok=True)

    # --- GLOBAL tone: one fixed levels curve for ALL frames (no per-frame pumping) ---
    grays = [load_gray(f, prof) for f in frames]
    if b <= a:
        a, b = 0.0, 1.0
    print(f"global levels: black={a:.3f} white={b:.3f} gamma={gam}")

    def tone_global(g):
        g = np.clip((g - a) / (b - a), 0.0, 1.0)
        return g ** gam if gam != 1.0 else g

    # --- pass 2: encode each frame with the fixed global tone ---
    fdir = os.path.join(BUILD, "_stable_frames")
    shutil.rmtree(fdir, ignore_errors=True)
    os.makedirs(fdir)
    packed = []
    for i, (f, g) in enumerate(zip(frames, grays)):
        b_ = run(f, prof, frame=i, gray=tone_global(g))
        packed.append(pack(b_))
        Image.fromarray(amber(preview_gray(b_))).save(os.path.join(fdir, f"p{i:04d}.png"))
        if i % 40 == 0 or i == len(frames) - 1:
            print(f"\r  encoded {i + 1}/{len(frames)}", end="", flush=True)
    print()

    n, fb = len(packed), len(packed[0])
    binpath = os.path.join(BUILD, name + ".bin")
    with open(binpath, "wb") as o:
        o.write(b"PXM1")
        o.write(bytes([n & 255, (n >> 8) & 255, fb & 255, (fb >> 8) & 255]))
        for p in packed:
            o.write(bytes(p))

    # --- metrics (the whole point: iterate until good) ---
    arr = np.frombuffer(b"".join(bytes(p) for p in packed), dtype=np.uint8).reshape(n, fb)
    solid = (arr == 0) | (arr == 0xFF)
    churn = (arr[1:] != arr[:-1]).mean()
    bits = np.unpackbits(arr, axis=1).mean(axis=1)
    print(f"WROTE {binpath}  ({n}x{fb}B = {os.path.getsize(binpath)} B)")
    print(f"METRICS  churn={churn:.3f}  solid={solid.mean():.3f}  "
          f"dithered={1 - solid.mean():.3f}  "
          f"bright[min={bits.min():.2f} max={bits.max():.2f} swing={bits.max() - bits.min():.2f}]  "
          f"maxjump={np.abs(np.diff(bits)).max():.3f}")

    out = os.path.join(BUILD, name + ".mp4")
    subprocess.run(["ffmpeg", "-y", "-framerate", "14", "-i", os.path.join(fdir, "p%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", out],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"PREVIEW {out}")


if __name__ == "__main__":
    main()
