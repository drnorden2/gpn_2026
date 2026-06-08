"""Dither dispatch. mode -> binary (H,W) uint8 {0,1}. Threshold is at 0.5 in the
working space the caller passes (linear by default)."""
import numpy as np

from .dither_dbs import dbs
from .dither_ed import KERNELS, diffuse
from .masks import bayer, blue_noise

ORDERED = {"threshold", "bayer2", "bayer4", "bayer8", "bluenoise", "bluenoise_t"}
MODES = ["threshold", "bayer2", "bayer4", "bayer8", "bluenoise", "bluenoise_t",
         *KERNELS.keys(), "dbs"]


def _tile(mask, shape):
    H, W = shape
    mh, mw = mask.shape
    return np.tile(mask, (H // mh + 1, W // mw + 1))[:H, :W]


def _ordered(g, mask):
    return (np.asarray(g) > _tile(mask, g.shape)).astype(np.uint8)


def dither(g, mode="fs", frame=0, serpentine=True, dbs_passes=6):
    g = np.clip(np.asarray(g, dtype=np.float64), 0, 1)
    if mode == "threshold":
        return (g >= 0.5).astype(np.uint8)
    if mode in ("bayer2", "bayer4", "bayer8"):
        return _ordered(g, bayer(int(mode[5:])))
    if mode == "bluenoise":
        return _ordered(g, blue_noise())
    if mode == "bluenoise_t":
        m = blue_noise()
        # temporal decorrelation: golden-ratio toroidal shift per frame (STBN-ish)
        sy = int(frame * 0.6180339887 * m.shape[0]) % m.shape[0]
        sx = int(frame * 0.7548776662 * m.shape[1]) % m.shape[1]
        return _ordered(g, np.roll(m, (sy, sx), axis=(0, 1)))
    if mode in KERNELS:
        return diffuse(g, mode, serpentine=serpentine)
    if mode == "dbs":
        return dbs(g, max_passes=dbs_passes)
    raise ValueError(f"unknown dither mode {mode!r}")
