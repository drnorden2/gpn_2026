"""Downsample to the target grid (switchable filter + aspect handling)."""
import numpy as np
from PIL import Image

FILTERS = {
    "box": Image.BOX,            # area-average
    "area": Image.BOX,
    "bilinear": Image.BILINEAR,
    "hamming": Image.HAMMING,
    "lanczos": Image.LANCZOS,
    "nearest": Image.NEAREST,
}


def _to_pil(g):
    return Image.fromarray((np.clip(g, 0, 1) * 65535).astype(np.uint16), mode="I;16")


def _from_pil(im):
    return np.asarray(im, dtype=np.float64) / 65535.0


def resample(g, size, filt="lanczos", aspect="stretch", pad=0.0):
    """g: 2D float [0,1] -> (Ht, Wt) float. size=(Wt, Ht).

    aspect: stretch (fill, ignore ratio) | fit (preserve ratio, pad) |
            crop (preserve ratio, center-crop)."""
    Wt, Ht = size
    f = FILTERS[filt]
    im = _to_pil(g)
    if aspect == "stretch":
        out = im.resize((Wt, Ht), f)
        return _from_pil(out)

    sw, sh = im.size
    if aspect == "crop":
        scale = max(Wt / sw, Ht / sh)
        rw, rh = round(sw * scale), round(sh * scale)
        im = im.resize((rw, rh), f)
        left, top = (rw - Wt) // 2, (rh - Ht) // 2
        out = im.crop((left, top, left + Wt, top + Ht))
        return _from_pil(out)
    if aspect == "fit":
        scale = min(Wt / sw, Ht / sh)
        rw, rh = max(1, round(sw * scale)), max(1, round(sh * scale))
        im = im.resize((rw, rh), f)
        canvas = np.full((Ht, Wt), float(pad), dtype=np.float64)
        r = _from_pil(im)
        y0, x0 = (Ht - rh) // 2, (Wt - rw) // 2
        canvas[y0:y0 + rh, x0:x0 + rw] = r
        return canvas
    raise ValueError(f"unknown aspect {aspect!r}")
