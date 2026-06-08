#!/usr/bin/env /usr/bin/python3
"""Encode a source-frame folder into a CAPTIONED box-pixel movie (.CAP) — the box
image with real ROM-font captions composited in, made possible by the half-font +
inverse-video scheme (concepts/half-font-inversion.md).

  /usr/bin/python3 encode_captioned.py CAPTIONS [profile] [srcdir] [name] [a] [b] [gam]
  defaults: stable_video  source_frames  matrix_capt  0.10  0.82  1.0

Picture path is identical to encode_stable.py (ONE global tone curve => no brightness
pumping; temporally-stable dither => no boil). Each 2000-byte box frame is mapped to a
half-font char+attr page (box glyphs 128..255 + inverse-video attr), then the captions
active on that frame are baked in as ASCII on a cleared black strip.

Output: PXM1 movie, frame_bytes = 4000 (char/attr interleaved text page). The text-mode
player (TEXTPLAY.EXE) plays *.CAP with the half-font loaded; render preview on the Mac
with caption/preview.py. numpy + PIL -> run with /usr/bin/python3.
"""
import glob
import os
import struct
import sys

import numpy as np

from caption import track
from caption.halffont import pattern_to_cell
from convert import PROFILES, pack, run
from convert.luma import to_gray

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
COLS, ROWS = 80, 25


def load_gray(fp, prof):
    from PIL import Image
    g = np.asarray(Image.open(fp).convert("RGB"), np.float64) / 255.0
    return to_gray(g, mode=prof.get("luma", "rec709"),
                   linear=prof.get("luma_linear", True), invert=prof.get("invert", False))


def page_for_frame(patterns, cues, i):
    """2000 box-pattern bytes -> 4000-byte half-font char/attr page with captions."""
    p = np.frombuffer(patterns, np.uint8).reshape(ROWS, COLS)
    char, attr = pattern_to_cell(p)
    char, attr = track.overlay(char, attr, cues, i)
    page = np.empty((ROWS * COLS, 2), np.uint8)
    page[:, 0] = char.reshape(-1)
    page[:, 1] = attr.reshape(-1)
    return page.tobytes()


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: encode_captioned.py CAPTIONS [profile] [srcdir] [name] [a] [b] [gam]")
    capfile = sys.argv[1]
    profile = sys.argv[2] if len(sys.argv) > 2 else "stable_video"
    srcdir = os.path.join(HERE, sys.argv[3] if len(sys.argv) > 3 else "source_frames")
    name = sys.argv[4] if len(sys.argv) > 4 else "matrix_capt"
    a = float(sys.argv[5]) if len(sys.argv) > 5 else 0.10
    b = float(sys.argv[6]) if len(sys.argv) > 6 else 0.82
    gam = float(sys.argv[7]) if len(sys.argv) > 7 else 1.0

    cues = track.parse(capfile)
    frames = sorted(glob.glob(os.path.join(srcdir, "f*.png")))
    if not frames:
        sys.exit(f"no f*.png frames in {srcdir}")
    prof = PROFILES[profile]
    os.makedirs(BUILD, exist_ok=True)
    print(f"captions: {len(cues)} cues from {capfile}; {len(frames)} frames; profile {profile}")

    # GLOBAL tone: one fixed levels curve for ALL frames (no per-frame pumping).
    grays = [load_gray(f, prof) for f in frames]
    if b <= a:
        a, b = 0.0, 1.0
    print(f"global levels: black={a:.3f} white={b:.3f} gamma={gam}")

    def tone(g):
        g = np.clip((g - a) / (b - a), 0.0, 1.0)
        return g ** gam if gam != 1.0 else g

    pages = []
    for i, (f, g) in enumerate(zip(frames, grays)):
        patterns = pack(run(f, prof, frame=i, gray=tone(g)))
        pages.append(page_for_frame(patterns, cues, i))
        if i % 40 == 0 or i == len(frames) - 1:
            print(f"\r  encoded {i + 1}/{len(frames)}", end="", flush=True)
    print()

    out = os.path.join(BUILD, name + ".cap")
    with open(out, "wb") as o:
        o.write(b"PXM1" + struct.pack("<HH", len(pages), COLS * ROWS * 2))
        for pg in pages:
            o.write(pg)
    print(f"WROTE {out}  ({len(pages)}x4000B = {os.path.getsize(out)} B)")

    # how many cells per captioned frame actually carry text (sanity: captions landed)
    arr = np.frombuffer(b"".join(pages), np.uint8).reshape(len(pages), ROWS * COLS, 2)
    txt = (arr[:, :, 0] < 0x80).sum(1)
    capframes = int((txt > 0).sum())
    print(f"caption cells: max {int(txt.max())}/frame; {capframes}/{len(pages)} frames captioned")
    return out


if __name__ == "__main__":
    main()
