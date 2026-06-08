#!/usr/bin/env /usr/bin/python3
"""Per-cell SHADED box-pixel encoder -- adds the "colours" (amber intensity) channel
to the 2000-char / 160x100 text-mode format, for the Compaq's double-buffered text mode.

Each 80x25 cell gets:
  - a box PATTERN   (char byte)      -> the 160x100 spatial detail (unchanged)
  - a fg / bg LEVEL (attribute byte) -> the tonal channel (CGA attribute the plasma
                                        renders as two amber intensities)

Per-cell adaptive 2-level (block-truncation) on **linear-light** luma: the cell's
sub-pixels split at their mean into a foreground group and a background group, each
quantised to the nearest amber level. Smooth regions collapse to a solid mid-intensity
cell (no dither noise); edges keep the box pattern. Far better tone than global 1-bit.

Output = the native TEXT PAGE: 4000 bytes per frame, char/attr interleaved, ready to
`rep movs` into the off-screen text page and page-flip. Movie = 'PXM1' header with
frame_bytes = 4000 (the renderer + player treat that as a shaded frame).

Run with /usr/bin/python3 (numpy + PIL). render.py owns the palette.
"""
import struct
import sys

import numpy as np
from PIL import Image

import render

W, H, COLS, ROWS, FRAMEB = render.W, render.H, render.COLS, render.ROWS, render.FRAMEB
_INT = np.array([p[1] for p in render.PALETTE], np.float32)         # level intensities [0,.5,1]
_ATTR = np.array([p[0] for p in render.PALETTE], np.uint8)          # level -> attr byte (bg=0)

# luma->level decision boundaries (midpoints between the modelled amber intensities)
_BOUNDS = (_INT[:-1] + _INT[1:]) / 2.0                              # [0.25, 0.75]
_LVLNAME = ("off", "dim", "full")

# CLAHE tile layout — mirrors box_stream.cpp Clahe() exactly
_CLAHE_TX, _CLAHE_TY = 8, 4


def clahe_frame(luma, clip_pct=300):
    """Contrast-Limited Adaptive Histogram Equalization matching box_stream.cpp Clahe().

    8x4 tiles over 160x100 (tileW=20, tileH=25), bilinear interpolation between LUTs.
    Operates on perceptual (sRGB) float32 luma 0..1; returns same shape/dtype.
    """
    TX, TY = _CLAHE_TX, _CLAHE_TY
    tileW, tileH = W // TX, H // TY          # 20, 25
    tilePix = tileW * tileH                  # 500
    clip = max(2, clip_pct * tilePix // 256 // 100)   # 5 at clip_pct=300

    gray = (luma * 255.0).clip(0, 255).astype(np.uint8)

    # Build per-tile LUTs (TY, TX, 256)
    lut = np.zeros((TY, TX, 256), np.float32)
    for gy in range(TY):
        for gx in range(TX):
            tile = gray[gy * tileH:(gy + 1) * tileH, gx * tileW:(gx + 1) * tileW]
            hist = np.bincount(tile.ravel(), minlength=256).astype(np.int32)
            excess = int(np.maximum(hist - clip, 0).sum())
            hist = np.minimum(hist, clip)
            add, rem = excess // 256, excess % 256
            hist += add
            hist[:rem] += 1
            cdf = np.cumsum(hist)
            lut[gy, gx] = np.clip(cdf * 255.0 / tilePix, 0, 255)

    # Compute tile grid coords and blend weights for every pixel (vectorised)
    ys = np.arange(H, dtype=np.int32)
    xs = np.arange(W, dtype=np.int32)

    fy = ys - tileH // 2
    gy0 = np.where(fy < 0, 0, np.where(fy // tileH >= TY - 1, TY - 1, fy // tileH))
    wy  = np.where(fy < 0, 0, np.where(fy // tileH >= TY - 1, 0,
                                        (fy % tileH) * 256 // tileH))
    gy1 = np.minimum(gy0 + 1, TY - 1)

    fx = xs - tileW // 2
    gx0 = np.where(fx < 0, 0, np.where(fx // tileW >= TX - 1, TX - 1, fx // tileW))
    wx  = np.where(fx < 0, 0, np.where(fx // tileW >= TX - 1, 0,
                                        (fx % tileW) * 256 // tileW))
    gx1 = np.minimum(gx0 + 1, TX - 1)

    # Gather four LUT corners for each pixel via advanced indexing
    gy0_2d = gy0[:, np.newaxis]; gy1_2d = gy1[:, np.newaxis]
    gx0_2d = gx0[np.newaxis, :]; gx1_2d = gx1[np.newaxis, :]
    wy_f   = wy[:, np.newaxis].astype(np.float32)
    wx_f   = wx[np.newaxis, :].astype(np.float32)

    a = lut[gy0_2d, gx0_2d, gray]
    b = lut[gy0_2d, gx1_2d, gray]
    c = lut[gy1_2d, gx0_2d, gray]
    d = lut[gy1_2d, gx1_2d, gray]
    top = a + (b - a) * wx_f / 256.0
    bot = c + (d - c) * wx_f / 256.0
    return ((top + (bot - top) * wy_f / 256.0) / 255.0).astype(np.float32)


def detail_weighted_hist(lumas, bins=256, base=0.04):
    """Accumulate a luminance histogram over the WHOLE clip, weighting each pixel by
    its local gradient magnitude (+ a small `base` so flat regions aren't fully
    ignored). Mass concentrates at the luma values where real DETAIL/texture lives —
    in dark games like Doom that's the shadowed wall/enemy texture, not the flat
    bright HUD plate or the black void."""
    hist = np.zeros(bins, np.float64)
    for g in lumas:
        gy, gx = np.gradient(g.astype(np.float64))
        d = np.hypot(gx, gy)
        mx = float(d.max())
        w = d + base * mx if mx > 0 else np.ones_like(g)
        idx = np.clip((np.clip(g, 0, 1) * (bins - 1)).astype(int), 0, bins - 1)
        hist += np.bincount(idx.ravel(), weights=w.ravel(), minlength=bins)
    return hist


def calibrate_curve(lumas, bins=256, clip_limit=3.0):
    """First-pass CALIBRATION: derive ONE global tone curve (LUT, input luma -> [0,1])
    that spends the 3 plasma levels (off/dim/full) by DETAIL density. Detail-weighted histogram
    equalization with a CLAHE-style clip limit (caps how much any single luma bin is
    amplified, so near-flat near-black isn't blown into noise). Applied to every frame
    identically => no brightness pumping; emphasis lands on the tiny dark details."""
    h = detail_weighted_hist(lumas, bins)
    if clip_limit > 0:
        limit = clip_limit * h.sum() / bins
        excess = float(np.maximum(h - limit, 0).sum())
        h = np.minimum(h, limit) + excess / bins
    cdf = np.cumsum(h)
    cdf /= cdf[-1]
    return cdf.astype(np.float64)


def apply_curve(g, cdf, bins=256):
    idx = np.clip((np.clip(g, 0, 1) * (bins - 1)).astype(int), 0, bins - 1)
    return cdf[idx]


def curve_report(cdf, bins=256):
    """For each amber level, the ORIGINAL-luma window that now maps into it — i.e.
    'what shading the calibration chose'. Returns list of (name, lo_luma, hi_luma)."""
    edges = [0.0]
    for b in _BOUNDS:
        j = int(np.searchsorted(cdf, b))
        edges.append(min(max(j / (bins - 1), 0.0), 1.0))
    edges.append(1.0)
    return [(_LVLNAME[i], edges[i], edges[i + 1]) for i in range(len(_LVLNAME))]


def linear_luma(path):
    """image -> (100,160) luma in 0..1. Downsample in LINEAR light (correct
    averaging), then gamma-encode back to PERCEPTUAL so the per-cell levels match
    visible brightness (quantising linear directly crushes midtones to black)."""
    a = np.asarray(Image.open(path).convert("RGB"), np.float32) / 255.0
    lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)   # sRGB->linear
    luma = lin @ np.array([0.2126, 0.7152, 0.0722], np.float32)             # (h,w)
    im16 = Image.fromarray((luma * 65535).clip(0, 65535).astype(np.uint16))
    im16 = im16.resize((W, H), Image.LANCZOS)                               # average in linear
    lin = np.asarray(im16, np.float32) / 65535.0
    return np.where(lin <= 0.0031308, lin * 12.92,                          # linear -> perceptual
                    1.055 * np.power(lin, 1 / 2.4) - 0.055).clip(0, 1)


def encode_frame(luma, var_thresh=0.10):
    """(100,160) linear luma 0..1 -> 4000-byte interleaved char/attr text page.

    HARDWARE MODEL (confirmed 2026-06-07): the plasma lights a cell's box-pixels at ONE
    intensity — full (attr 0x07) or dim (attr 0x0F) — over a BLACK background. There
    is NO second lit level per cell and NO usable background colour (a non-zero high nibble
    sets bit 7 = BLINK). So every cell = black bg + a box pattern of pixels at a single ink
    level. Tone below the ink comes from the box DITHER; the dim/full choice is the coarse
    level. Attribute bytes are therefore ALWAYS in {0x00, 0x0F, 0x07} — bit 7 never set.

    var_thresh: cells whose 8 sub-pixels span less than this (a FLAT cell) collapse to a
    SOLID cell at the nearest of the 3 levels (off/dim/full) — instead of a dithered box
    pattern that BOILS frame-to-frame on video. Detail cells keep the box pattern.
    """
    # gather the 8 sub-pixels of each cell, index i = subrow*2 + subcol (box bit order)
    flat = luma.reshape(ROWS, 4, COLS, 2).transpose(0, 2, 1, 3).reshape(ROWS, COLS, 8)
    m = flat.mean(-1, keepdims=True)
    on = flat >= m                                       # (25,80,8) lit (foreground) group
    n_on = on.sum(-1)
    ink = np.where(n_on > 0, (flat * on).sum(-1) / np.maximum(n_on, 1), m[..., 0])
    # ink level for the lit pixels = nearest NON-OFF level (dim=1 or full=2); bg is BLACK
    ink_lvl = 1 + np.abs(ink[..., None] - _INT[1:]).argmin(-1)
    char = (on.astype(np.uint8) * (1 << np.arange(8, dtype=np.uint8))).sum(-1).astype(np.uint8)
    lvl = ink_lvl                                        # (25,80) level index per cell
    # FLAT cells -> solid fill at the nearest level INCLUDING off (kills box-pattern boil)
    span = flat.max(-1) - flat.min(-1)
    flat_cell = span < var_thresh
    mean_lvl = np.abs(m[..., 0][..., None] - _INT).argmin(-1)   # nearest of {off,dim,full}
    char = np.where(flat_cell, np.where(mean_lvl > 0, np.uint8(0xFF), np.uint8(0x00)),
                    char).astype(np.uint8)
    lvl = np.where(flat_cell, mean_lvl, lvl)
    # detail cell with no lit pixels -> off (no stray dim attr on an all-black cell)
    lvl = np.where((~flat_cell) & (char == 0), 0, lvl)
    attr = _ATTR[lvl].astype(np.uint8)                   # always in {0x00,0x0F,0x07}: no bit 7
    page = np.empty((ROWS * COLS, 2), np.uint8)
    page[:, 0] = char.reshape(-1)
    page[:, 1] = attr.reshape(-1)
    return page.tobytes()


def encode_image(path):
    return encode_frame(linear_luma(path))


def encode_movie(frame_paths, out):
    pages = [encode_frame(linear_luma(p)) for p in frame_paths]
    with open(out, "wb") as f:
        f.write(b"PXM1" + struct.pack("<HH", len(pages), FRAMEB * 2))
        for pg in pages:
            f.write(pg)
    return len(pages)


if __name__ == "__main__":
    # shade.py <image> <out.bin>   -> single 4000-byte shaded frame
    page = encode_image(sys.argv[1])
    open(sys.argv[2], "wb").write(page)
    print(f"wrote {sys.argv[2]} ({len(page)} bytes, shaded char/attr page)")
