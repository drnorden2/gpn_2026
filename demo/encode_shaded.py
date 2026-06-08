#!/usr/bin/env /usr/bin/python3
"""Encode a source-frame folder into a SHADED box-pixel movie (4000-byte char+attr
text page per frame) that drives the Compaq plasma's HALF-INTENSITY amber levels —
the real-hardware text-mode player (textplayer.c/playcpq.c), not the VGA mono one.

vs shade.py: same per-cell block-truncation into the 4-level amber palette, but the
luma is normalized GLOBALLY over the whole clip (one fixed black/white curve) so the
amber levels don't pump frame-to-frame — the same fix that stabilized the 1-bit clip.

  /usr/bin/python3 encode_shaded.py [srcdir] [name] [black] [white] [gamma]
  defaults: source_frames  matrix_shaded  0.10  0.95  1.0
"""
import glob
import os
import struct
import sys

import numpy as np

import render
import shade

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")


def main():
    srcdir = os.path.join(HERE, sys.argv[1] if len(sys.argv) > 1 else "source_frames")
    name = sys.argv[2] if len(sys.argv) > 2 else "matrix_shaded"
    # Tone mode: "calib [clip]" = content-adaptive detail-weighted calibration (spend
    # the 4 amber levels where the DETAIL is — best for dark, fine-detail content like
    # Doom). Otherwise linear levels: <black> <white> <gamma>.
    calib = len(sys.argv) > 3 and sys.argv[3] == "calib"
    if calib:
        clip = float(sys.argv[4]) if len(sys.argv) > 4 else 3.0
    else:
        a = float(sys.argv[3]) if len(sys.argv) > 3 else 0.10
        b = float(sys.argv[4]) if len(sys.argv) > 4 else 0.95
        gam = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0

    frames = sorted(glob.glob(os.path.join(srcdir, "f*.png")))
    if not frames:
        sys.exit(f"no f*.png frames in {srcdir}")
    os.makedirs(BUILD, exist_ok=True)

    # GLOBAL tone (one curve for the whole clip -> no per-frame brightness pumping).
    lumas = [shade.linear_luma(p) for p in frames]
    if calib:
        cdf = shade.calibrate_curve(lumas, clip_limit=clip)
        toned = [shade.apply_curve(g, cdf) for g in lumas]
        print(f"CALIBRATED detail-weighted curve (clip={clip})  ({len(frames)} frames)")
        for nm, lo, hi in shade.curve_report(cdf):
            print(f"   {nm:<4} <- orig luma [{lo:.2f}, {hi:.2f}]")
    else:
        if b <= a:
            a, b = 0.0, 1.0
        print(f"global levels: black={a:.3f} white={b:.3f} gamma={gam}  ({len(frames)} frames)")

        def tone(g):
            g = np.clip((g - a) / (b - a), 0.0, 1.0)
            return g ** gam if gam != 1.0 else g
        toned = [tone(g) for g in lumas]

    pages = [shade.encode_frame(g) for g in toned]
    binpath = os.path.join(BUILD, name + ".bin")
    with open(binpath, "wb") as f:
        f.write(b"PXM1" + struct.pack("<HH", len(pages), shade.FRAMEB * 2))
        for pg in pages:
            f.write(pg)
    print(f"WROTE {binpath}  ({len(pages)}x{shade.FRAMEB * 2}B = {os.path.getsize(binpath)} B)")

    # --- stability metrics: char (pattern) churn vs attr (shade) churn ---
    arr = np.frombuffer(b"".join(pages), np.uint8).reshape(len(pages), shade.FRAMEB, 2)
    ch, at = arr[..., 0], arr[..., 1]
    print(f"METRICS  char_churn={(ch[1:] != ch[:-1]).mean():.3f}  "
          f"attr_churn={(at[1:] != at[:-1]).mean():.3f}  "
          f"cell_churn={((ch[1:] != ch[:-1]) | (at[1:] != at[:-1])).mean():.3f}")
    # amber-level histogram (how much uses which of the 3 real fg levels) + blink guard
    fg = at & 0x0F
    levmap = {0x0: "off", 0xF: "dim", 0x7: "full"}      # confirmed polarity: 7=full, F=dim
    counts = {levmap.get(v, hex(v)): int((fg == v).sum()) for v in (0x0, 0xF, 0x7)}
    tot = sum(counts.values())
    print("  fg-level mix: " + "  ".join(f"{k}={100*v/tot:.0f}%" for k, v in counts.items()))
    blink = int((at & 0x80).astype(bool).sum())
    assert blink == 0, f"FAIL: {blink} cells set bit 7 (BLINK) -- encoder regressed"
    assert set(int(v) for v in set(at.ravel())) <= {0x00, 0x0F, 0x07}, \
        f"FAIL: attrs outside the blink-free 3-level set: {sorted(set(at.ravel()))}"

    out = os.path.join(BUILD, name + ".mp4")
    cfg = render.RenderConfig(geometry="x4", shading="halfcell", look="plasma")
    w, h, n = render.render_movie(binpath, out, cfg=cfg, fps=14)
    print(f"PREVIEW {out}  ({w}x{h}, {n} frames, amber/halfcell)")


if __name__ == "__main__":
    main()
