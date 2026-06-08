#!/usr/bin/env /usr/bin/python3
"""Roto-style 3-shade encoder → .CAP (PXM1, 4000 B/frame, half-font + inversion).

Combines the roto aesthetic (crisp ink outlines from sobel edge detection) with
shade.encode_frame (off/dim/full amber block-truncation) instead of hard threshold.
Interior luminance is partially preserved (washout=0.5) so all 3 levels appear.

Pipeline per frame:
  1. tone: autocontrast(4%/4%) + clahe — sharpen local contrast
  2. edge detection (sobel) → edge mask at cell resolution
  3. partial washout: interior pushed 50% toward white, halo protected
  4. ink burn: edge pixels forced to 0 → shade assigns them dark
  5. shade.encode_frame → 3-level block-truncation char+attr
  6. half-font + inversion transform (128-glyph .CAP encoding)
  7. caption overlay (speaker name + dialogue)

Global tone calibration prevents per-frame brightness pumping.

Usage:
  ./encode_roto3.py [srcdir] [capfile] [outfile]
  ./encode_roto3.py source_frames caption/matrix.captions.txt dosroot/MXROTO.CAP
"""
import glob
import os
import struct
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render
import shade
from caption import track
from convert import edges as E
from convert.luma import to_gray
from convert.resample import resample
from convert.spaces import to_space
from convert.tone import apply_tone

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")

TONE_OPS = [{"op": "autocontrast", "lo": 4, "hi": 4}, {"op": "clahe", "clip": 2.0}]
EDGE_THRESH = 0.10
HALO = 1
WASHOUT_STR = 0.5   # 0=keep full tone, 1.0=full white; 0.5 keeps 3 visible levels

# Half-font + inversion attr remapping (same as encode_halfshade.py)
NORM_ATTR = {0x07: 0x07, 0x0F: 0x08, 0x00: 0x00}
INV_ATTR  = {0x07: 0x70, 0x0F: 0x80, 0x00: 0x00}


def roto3_luma(path):
    """Return roto-preprocessed (100,160) float32 luma for shade.encode_frame."""
    img = np.asarray(Image.open(path).convert("RGB"), np.float64) / 255.0
    g = to_gray(img, mode="rec709", linear=True)
    g = apply_tone(g, TONE_OPS)
    mag = resample(E.sobel_mag(g), (render.W, render.H), "area", "stretch")
    edges = (mag >= EDGE_THRESH).astype(np.float64)
    g = to_space(g, "linear")
    g = resample(g, (render.W, render.H), "lanczos", "stretch")
    protect = E.dilate(edges, HALO)
    g = E.washout(g, protect, WASHOUT_STR, "white", 2.0)
    g = np.where(edges > 0.5, 0.0, g)   # ink: force edge pixels to black
    return g.astype(np.float32)


def halfshade_transform(raw, cues, frame_idx):
    """Convert shade-format bytes (char=pattern, attr={0x00,0x0F,0x07}) →
    half-font .CAP bytes (char=128+canon, attr=half-font-encoded) + captions."""
    cells = np.frombuffer(raw, np.uint8).reshape(render.ROWS, render.COLS, 2).copy()
    p  = cells[:, :, 0].astype(np.int32)
    at = cells[:, :, 1].copy()
    canon    = np.minimum(p, 255 - p)
    inv_mask = p >= 128
    new_char = (128 + canon).astype(np.uint8)
    new_attr = at.copy()
    for orig, new in NORM_ATTR.items():
        new_attr[~inv_mask & (at == orig)] = new
    for orig, new in INV_ATTR.items():
        new_attr[ inv_mask & (at == orig)] = new
    new_char, new_attr = track.overlay(new_char, new_attr, cues, frame_idx)
    return np.stack([new_char, new_attr], axis=2).tobytes()


def main():
    srcdir  = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "source_frames")
    capfile = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "caption", "matrix.captions.txt")
    dst     = sys.argv[3] if len(sys.argv) > 3 else os.path.join(HERE, "dosroot", "MXROTO.CAP")

    frames = sorted(glob.glob(os.path.join(srcdir, "f*.png")))
    if not frames:
        sys.exit(f"no f*.png in {srcdir}")
    os.makedirs(BUILD, exist_ok=True)

    cues = track.parse(capfile)
    print(f"captions: {len(cues)} cues  |  frames: {len(frames)}")

    print("pass 1/2: roto preprocessing + global calibration...")
    lumas = []
    for i, f in enumerate(frames):
        lumas.append(roto3_luma(f))
        if i % 60 == 59 or i == len(frames) - 1:
            print(f"\r  {i+1}/{len(frames)}", end="", flush=True)
    print()

    cdf = shade.calibrate_curve(lumas)
    for nm, lo, hi in shade.curve_report(cdf):
        print(f"   {nm:<4} <- [{lo:.2f}, {hi:.2f}]")

    print("pass 2/2: shade encode + half-font transform...")
    out_frames = []
    for i, g in enumerate(lumas):
        shd_bytes = shade.encode_frame(shade.apply_curve(g, cdf))
        out_frames.append(halfshade_transform(shd_bytes, cues, i))
        if i % 60 == 59 or i == len(lumas) - 1:
            print(f"\r  {i+1}/{len(lumas)}", end="", flush=True)
    print()

    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    fbytes = render.ROWS * render.COLS * 2   # 4000
    with open(dst, "wb") as f:
        f.write(b"PXM1" + struct.pack("<HH", len(out_frames), fbytes))
        for fr in out_frames:
            f.write(fr)
    sz = os.path.getsize(dst)
    print(f"wrote: {dst}  ({len(out_frames)} x {fbytes} B = {sz//1024} KB)")
    print(f"play:  HALFPLAY.EXE {os.path.basename(dst)}")


if __name__ == "__main__":
    main()
