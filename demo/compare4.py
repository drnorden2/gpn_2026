#!/usr/bin/env /usr/bin/python3
"""4-way shading comparison — renders all variants side-by-side to a video.

Variants (2x2 grid, top-left to bottom-right):
  A  Baseline    current: linear black=0.10 white=0.95, var_thresh=0.10
  B  Smoother    linear + var_thresh=0.20  (more solid fills, less boil)
  C  Calib       detail-weighted calibration curve, var_thresh=0.10
  D  CLAHE       local contrast boost (clahe) before shading, linear levels

Usage:
  ./compare4.py [srcdir] [pattern] [outname]
  ./compare4.py source_frames "f*.png" compare4
  ./compare4.py doom/frames "frame_*.png" doom_compare4
"""
import glob
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render
import shade
from convert.tone import clahe as clahe_fn

HERE  = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
CFG   = render.RenderConfig(geometry="x2", shading="halfcell", look="plasma")

# panel size at geometry="x2": 160*2 x 100*2
PW, PH = render.W * 2, render.H * 2           # 320 x 200 per panel
GRID_W, GRID_H = PW * 2 + 4, PH * 2 + 4      # 2x2 grid with 2px gap
GAP = 2
LABELS = ["A  Baseline", "B  Smoother", "C  Calib", "D  CLAHE"]
POSITIONS = [(0, 0), (PW + GAP, 0), (0, PH + GAP), (PW + GAP, PH + GAP)]
FPS = 14


def encode_variant(lumas, mode, **kw):
    """Encode all frames for one variant. Returns list of 4000-byte pages."""
    thresh = kw.pop("thresh", 0.10)
    if mode == "linear":
        a, b, gam = kw.get("black", 0.10), kw.get("white", 0.95), kw.get("gamma", 1.0)
        def tone(g):
            g = np.clip((g - a) / (b - a), 0.0, 1.0)
            return g ** gam if gam != 1.0 else g
        toned = [tone(g) for g in lumas]
    elif mode == "calib":
        cdf = shade.calibrate_curve(lumas, clip_limit=kw.get("clip", 3.0))
        toned = [shade.apply_curve(g, cdf) for g in lumas]
    elif mode == "clahe":
        a, b = kw.get("black", 0.10), kw.get("white", 0.95)
        def tone(g):
            g = clahe_fn(g, tiles=4, clip=2.0)
            return np.clip((g - a) / (b - a), 0.0, 1.0)
        toned = [tone(g) for g in lumas]
    else:
        toned = lumas
    return [shade.encode_frame(g, var_thresh=thresh) for g in toned]


def render_panel(page_bytes):
    """4000-byte interleaved char+attr -> RGB ndarray (PH x PW x 3)."""
    return render.render_vram(page_bytes, CFG)


def label_panel(rgb, text):
    im = Image.fromarray(rgb)
    draw = ImageDraw.Draw(im)
    draw.rectangle([0, 0, len(text) * 6 + 6, 14], fill=(0, 0, 0))
    draw.text((3, 2), text, fill=(255, 200, 0))
    return np.asarray(im)


def composite(panels):
    """4 panels -> (GRID_H x GRID_W x 3) frame."""
    out = np.zeros((GRID_H, GRID_W, 3), np.uint8)
    for panel, (x, y) in zip(panels, POSITIONS):
        out[y:y + PH, x:x + PW] = panel
    return out


def main():
    srcdir  = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "source_frames")
    pattern = sys.argv[2] if len(sys.argv) > 2 else "f*.png"
    outname = sys.argv[3] if len(sys.argv) > 3 else "compare4"
    frames  = sorted(glob.glob(os.path.join(srcdir, pattern)))
    if not frames:
        sys.exit(f"no f*.png in {srcdir}")
    os.makedirs(BUILD, exist_ok=True)

    print(f"loading {len(frames)} frames...")
    lumas = [shade.linear_luma(p) for p in frames]

    print("encoding 4 variants...")
    variants = [
        encode_variant(lumas, "linear", black=0.10, white=0.95, thresh=0.10),
        encode_variant(lumas, "linear", black=0.10, white=0.95, thresh=0.20),
        encode_variant(lumas, "calib",  clip=3.0,               thresh=0.10),
        encode_variant(lumas, "clahe",  black=0.10, white=0.95, thresh=0.10),
    ]
    print("  done")

    out = os.path.join(BUILD, outname + ".mp4")
    cmd = ["ffmpeg", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{GRID_W}x{GRID_H}", "-r", str(FPS),
           "-i", "pipe:0",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
           out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print(f"rendering {len(frames)} frames to {out}...")
    for i in range(len(frames)):
        panels = [label_panel(render_panel(variants[v][i]), LABELS[v]) for v in range(4)]
        frame = composite(panels)
        proc.stdin.write(frame.tobytes())
        if i % 60 == 59 or i == len(frames) - 1:
            print(f"\r  {i+1}/{len(frames)}", end="", flush=True)

    proc.stdin.close()
    proc.wait()
    print(f"\nwrote: {out}")
    subprocess.Popen(["open", out])
    print("opening in QuickTime...")


if __name__ == "__main__":
    main()
