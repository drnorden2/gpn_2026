#!/usr/bin/env python3
"""Encode a source-frame folder through a convert PROFILE into a box-pixel movie
(PXM1, 2000-byte char-only frames — what PLAYER.EXE/MOVIE.BIN consume) plus an
amber preview video (the faithful 640x400 DOS render, the way the plasma shows it).

  /usr/bin/python3 encode_roto.py [profile] [srcdir] [name]
  defaults: roto  source_frames  matrix_roto
"""
import glob
import os
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image

from convert import PROFILES, pack, run
from convert.pack import preview_gray

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")


def amber(gray):                       # (h,w) uint8 0/255 -> amber-on-black RGB
    g2 = (gray.astype(np.uint16) * 191 // 255).astype(np.uint8)
    return np.dstack([gray, g2, np.zeros_like(gray)])


def main():
    profile = sys.argv[1] if len(sys.argv) > 1 else "roto"
    srcdir = os.path.join(HERE, sys.argv[2] if len(sys.argv) > 2 else "source_frames")
    name = sys.argv[3] if len(sys.argv) > 3 else "matrix_roto"
    frames = sorted(glob.glob(os.path.join(srcdir, "f*.png")))
    if not frames:
        sys.exit(f"no f*.png frames in {srcdir}")
    os.makedirs(BUILD, exist_ok=True)
    prof = PROFILES[profile]
    fdir = os.path.join(BUILD, "_roto_frames")
    shutil.rmtree(fdir, ignore_errors=True)
    os.makedirs(fdir)

    packed = []
    for i, f in enumerate(frames):
        b = run(f, prof, frame=i)
        packed.append(pack(b))
        Image.fromarray(amber(preview_gray(b))).save(os.path.join(fdir, f"p{i:04d}.png"))
        if i % 20 == 0 or i == len(frames) - 1:
            print(f"\r  encoded {i + 1}/{len(frames)}", end="", flush=True)
    print()

    n, fb = len(packed), len(packed[0])
    binpath = os.path.join(BUILD, name + ".bin")
    with open(binpath, "wb") as o:
        o.write(b"PXM1")
        o.write(bytes([n & 255, (n >> 8) & 255, fb & 255, (fb >> 8) & 255]))
        for p in packed:
            o.write(bytes(p))
    print(f"WROTE {binpath}  ({n} frames x {fb} B = {os.path.getsize(binpath)} B)")

    out = os.path.join(BUILD, name + (".mp4" if shutil.which("ffmpeg") else ".gif"))
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-y", "-framerate", "14",
                        "-i", os.path.join(fdir, "p%04d.png"),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", out],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        ims = [Image.open(os.path.join(fdir, f"p{i:04d}.png")) for i in range(n)]
        ims[0].save(out, save_all=True, append_images=ims[1:], duration=71, loop=0, optimize=True)
    print(f"PREVIEW {out}")


if __name__ == "__main__":
    main()
