#!/usr/bin/env /usr/bin/python3
"""Encode a SHADED + CAPTIONED box-pixel movie (.SHD) — the multi-level amber shaded
picture with subtitles baked in as FULL-level box-pixels. Plays in the EXISTING shaded
player path (textplayer.c M_SHADED); no player change. The text is at the movie's
160x100 box resolution (chunkier than the crisp ROM text of .CAP) because amber shading
and a second font block can't coexist on the plasma (see caption/boxtext.py).

  /usr/bin/python3 encode_shaded_captioned.py CAPTIONS [srcdir] [name] [black] [white] [gam]
  defaults: source_frames  matrixc_shaded  0.10  0.95  1.0
"""
import glob
import os
import struct
import sys

import numpy as np

import render
import shade
from caption import boxtext, track

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: encode_shaded_captioned.py CAPTIONS [srcdir] [name] [black] [white] [gam]")
    capfile = sys.argv[1]
    srcdir = os.path.join(HERE, sys.argv[2] if len(sys.argv) > 2 else "source_frames")
    name = sys.argv[3] if len(sys.argv) > 3 else "matrixc_shaded"
    a = float(sys.argv[4]) if len(sys.argv) > 4 else 0.10
    b = float(sys.argv[5]) if len(sys.argv) > 5 else 0.95
    gam = float(sys.argv[6]) if len(sys.argv) > 6 else 1.0

    cues = track.parse(capfile)
    frames = sorted(glob.glob(os.path.join(srcdir, "f*.png")))
    if not frames:
        sys.exit(f"no f*.png frames in {srcdir}")
    os.makedirs(BUILD, exist_ok=True)
    print(f"captions: {len(cues)} cues; {len(frames)} frames")

    lumas = [shade.linear_luma(p) for p in frames]
    if b <= a:
        a, b = 0.0, 1.0
    print(f"global levels: black={a:.3f} white={b:.3f} gamma={gam}")

    def tone(g):
        g = np.clip((g - a) / (b - a), 0.0, 1.0)
        return g ** gam if gam != 1.0 else g

    # one rasterized mask per distinct caption text (cheap reuse across its frames)
    masks = {text: boxtext.render_mask(text) for _, _, text, _ in cues}

    pages = []
    for i, g in enumerate(lumas):
        page = shade.encode_frame(tone(g))
        act = track.active(cues, i)
        if act:
            page = boxtext.bake(page, masks[act[-1][2]])   # last (topmost) active cue
        pages.append(page)
        if i % 40 == 0 or i == len(frames) - 1:
            print(f"\r  encoded {i + 1}/{len(frames)}", end="", flush=True)
    print()

    out = os.path.join(BUILD, name + ".bin")
    with open(out, "wb") as f:
        f.write(b"PXM1" + struct.pack("<HH", len(pages), shade.FRAMEB * 2))
        for pg in pages:
            f.write(pg)
    print(f"WROTE {out}  ({len(pages)}x{shade.FRAMEB * 2}B = {os.path.getsize(out)} B)")

    prev = os.path.join(BUILD, name + ".mp4")
    cfg = render.RenderConfig(geometry="x4", shading="halfcell", look="plasma")
    w, h, n = render.render_movie(out, prev, cfg=cfg, fps=14)
    print(f"PREVIEW {prev}  ({w}x{h}, {n} frames, amber/halfcell + baked captions)")


if __name__ == "__main__":
    main()
