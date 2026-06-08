#!/usr/bin/env /usr/bin/python3
"""Rendering-strategy matrix for the quality benchmark.

Each variant maps a source image -> a 640x400 grayscale ndarray, the way that
rendering strategy would show it through the box-pixel pipeline. Grayscale is the
neutral choice for recognition (amber is a display preference, not a quality factor).

Strategies under test:
  fs_1bit       Floyd-Steinberg 1-bit (the original)
  ordered_1bit  Bayer 8x8 ordered 1-bit
  shade2/3      per-cell adaptive N-level (block-truncation) on PERCEPTUAL luma.
                3 is the HARDWARE CEILING (black/middle/full); a 4th shade needs the
                attribute bit that makes the cell blink, so shade4/shade8 are gone.
  shade3_linear shade3 but quantising LINEAR luma (proves perceptual matters)
  roto          edge-protected washout / rotoscope (line-art, 1-bit) -- the sparse-
                transfer mode (~23% cell churn/frame vs ~41% baseline). Tests
                whether that bandwidth win costs recognizability.
  objdither     object-dither refinement of roto (adaptive: dither tone, snap flats)
"""
import os
import sys

import numpy as np
from PIL import Image

# roto/objdither reuse the real device pipeline in demo/convert (the same code
# that produces the on-wire 1-bit box page), so the benchmark scores exactly what
# the Compaq would show -- not a bench-local reimplementation. demo/ on the path:
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from convert import PROFILES as _PROFILES, run as _convert_run  # noqa: E402

W, H, COLS, ROWS = 160, 100, 80, 25

# 8x8 Bayer matrix -> thresholds in (0,1)
_BAYER = np.array([
    [0, 32, 8, 40, 2, 34, 10, 42], [48, 16, 56, 24, 50, 18, 58, 26],
    [12, 44, 4, 36, 14, 46, 6, 38], [60, 28, 52, 20, 62, 30, 54, 22],
    [3, 35, 11, 43, 1, 33, 9, 41], [51, 19, 59, 27, 49, 17, 57, 25],
    [15, 47, 7, 39, 13, 45, 5, 37], [63, 31, 55, 23, 61, 29, 53, 21],
], np.float32)
_BAYER = (_BAYER + 0.5) / 64.0


def _luma(path, perceptual=True):
    """source -> (100,160) luma 0..1, downsampled in LINEAR light; returned in
    perceptual (gamma) space unless perceptual=False."""
    a = np.asarray(Image.open(path).convert("RGB"), np.float32) / 255.0
    lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    luma = lin @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    im = Image.fromarray((luma * 65535).clip(0, 65535).astype(np.uint16))
    linr = np.asarray(im.resize((W, H), Image.LANCZOS), np.float32) / 65535.0
    if not perceptual:
        return linr
    return np.where(linr <= 0.0031308, linr * 12.92,
                    1.055 * np.power(linr, 1 / 2.4) - 0.055).clip(0, 1)


def _grid4(sub):                       # (100,160) gray 0..1 -> 640x400 uint8
    g = (sub * 255).clip(0, 255).astype(np.uint8)
    return np.repeat(np.repeat(g, 4, 0), 4, 1)


def _fs_bits(L):                       # Floyd-Steinberg on (100,160) -> {0,1}
    g = L.astype(np.float64).copy()
    out = np.zeros((H, W), np.float32)
    for y in range(H):
        for x in range(W):
            new = 1.0 if g[y, x] >= 0.5 else 0.0
            out[y, x] = new
            err = g[y, x] - new
            if x + 1 < W:
                g[y, x + 1] += err * 7 / 16
            if y + 1 < H:
                if x > 0:
                    g[y + 1, x - 1] += err * 3 / 16
                g[y + 1, x] += err * 5 / 16
                if x + 1 < W:
                    g[y + 1, x + 1] += err * 1 / 16
    return out


def _ordered_bits(L):
    thr = _BAYER[np.arange(H)[:, None] % 8, np.arange(W)[None, :] % 8]
    return (L > thr).astype(np.float32)


def _btc(L, n_levels):
    """per-cell block-truncation to n_levels evenly-spaced grays."""
    pal = np.linspace(0.0, 1.0, n_levels).astype(np.float32)
    flat = L.reshape(ROWS, 4, COLS, 2).transpose(0, 2, 1, 3).reshape(ROWS, COLS, 8)
    m = flat.mean(-1, keepdims=True)
    on = flat >= m
    n_on = on.sum(-1)
    fg = np.where(n_on > 0, (flat * on).sum(-1) / np.maximum(n_on, 1), m[..., 0])
    n_off = 8 - n_on
    bg = np.where(n_off > 0, (flat * ~on).sum(-1) / np.maximum(n_off, 1), m[..., 0])
    fgl = pal[np.abs(fg[..., None] - pal).argmin(-1)]
    bgl = pal[np.abs(bg[..., None] - pal).argmin(-1)]
    sub = np.where(on, fgl[..., None], bgl[..., None])           # (25,80,8)
    sub = sub.reshape(ROWS, COLS, 4, 2).transpose(0, 2, 1, 3).reshape(H, W)
    return _grid4(sub)


def _edge(profile):
    """Run a convert-pipeline edge profile -> (100,160) 1-bit box page -> 640x400.
    `_convert_run` returns the exact on-wire box page (uint8 {0,1}); we expand it
    x4 the same way the device does, so it's apples-to-apples with the 1-bit
    variants above (which also expand a 160x100 page x4)."""
    def render(p):
        page = _convert_run(p, _PROFILES[profile])      # (100,160) uint8 {0,1}
        return _grid4(page.astype(np.float32))          # {0,1} -> 0/255, x4
    return render


VARIANTS = {
    "fs_1bit":       lambda p: _grid4(_fs_bits(_luma(p))),
    "ordered_1bit":  lambda p: _grid4(_ordered_bits(_luma(p))),
    # HARDWARE CEILING = 3 SHADES. The plasma shaded mode realizes only black /
    # middle / full; a 4th intensity needs the attribute high bit, which makes the
    # cell BLINK -> useless. So shade4/shade8 modelled levels the display CANNOT
    # produce (the old "shade8 wins" was an artifact). shade3 IS the achievable max.
    "shade2":        lambda p: _btc(_luma(p), 2),                 # black/full
    "shade3":        lambda p: _btc(_luma(p), 3),                 # black/mid/full -- hw max
    "shade3_linear": lambda p: _btc(_luma(p, perceptual=False), 3),  # 3-level, linear quant
    # The edge/washout mode (see module docstring). edge_calm is intentionally
    # excluded: run_edge_test measured it ~= baseline churn (40.5% vs 41.3%), so
    # it buys no bandwidth and isn't on the quality/bandwidth tradeoff frontier.
    "roto":          _edge("roto"),
    "objdither":     _edge("objdither"),
}
