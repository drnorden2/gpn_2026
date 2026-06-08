"""Modular conversion pipeline. A profile (dict) selects one mode per stage, so
modes are swappable without code changes:

  load -> luma(mono mapping) -> tone -> working space -> resample -> dither -> [pack]
"""
import numpy as np
from PIL import Image

from . import edges as E
from .dither import dither
from .luma import to_gray
from .resample import resample
from .spaces import to_space
from .tone import apply_tone

DEFAULTS = {
    "luma": "rec709",        # rec709|rec601|average|max
    "luma_linear": True,
    "invert": False,
    "tone": [],              # list of {'op':..,..}
    "space": "linear",       # linear|perceptual
    "size": (160, 100),
    "resample": "lanczos",   # box|area|bilinear|hamming|lanczos|nearest
    "aspect": "stretch",     # stretch|fit|crop
    "dither": "fs",          # see dither.MODES
    "dither_args": {},       # serpentine, dbs_passes
}


def _load(src):
    if isinstance(src, np.ndarray):
        return src.astype(np.float64) / (255.0 if src.max() > 1.0 else 1.0)
    im = Image.open(src).convert("RGB")
    return np.asarray(im, dtype=np.float64) / 255.0


def run(src, profile=None, frame=0, gray=None):
    """If `gray` (a 2-D float array in [0,1]) is given, use it directly as the
    toned luminance and skip load/luma/tone — the hook for GLOBAL (whole-clip)
    tone normalization, which kills the per-frame brightness pumping that
    independent autocontrast/CLAHE cause on video."""
    p = {**DEFAULTS, **(profile or {})}
    if gray is not None:
        g = np.clip(np.asarray(gray, dtype=np.float64), 0.0, 1.0)
    else:
        g = to_gray(_load(src), mode=p["luma"], linear=p["luma_linear"], invert=p["invert"])
        g = apply_tone(g, p["tone"])

    # Optional edge-protected washout / rotoscope stage. Edges are detected on the
    # ORIGINAL (pre-resample) gray; the mask is area-downsampled to output size.
    ecfg = p.get("edges")
    edges_small = None
    if ecfg:
        mag = resample(E.sobel_mag(g), p["size"], "area", p["aspect"])
        edges_small = (mag >= ecfg.get("thresh", 0.12)).astype(np.float64)

    g = to_space(g, p["space"])
    g = resample(g, p["size"], p["resample"], p["aspect"])

    if ecfg:
        protect = E.dilate(edges_small, ecfg.get("halo", 3))
        g = E.washout(g, protect, ecfg.get("washout", 0.6), ecfg.get("target", "local"),
                      ecfg.get("blur", 2.0), ecfg.get("posterize", 0),
                      ecfg.get("detail_thresh", 0.06), ecfg.get("detail_radius", 2))

    b = dither(g, mode=p["dither"], frame=frame, **p["dither_args"])

    if ecfg and ecfg.get("ink", False):
        b = E.ink(b, edges_small, ecfg.get("ink_value", 1))
    return b
