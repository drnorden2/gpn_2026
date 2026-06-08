"""Pre-dither tone shaping (each op toggleable via the profile). Perceptual [0,1].

Edges/contrast that survive 1-bit binarization are the biggest legibility win."""
import numpy as np

from .util import gaussian_blur


def brightness(g, amount=0.0):
    return np.clip(g + amount, 0, 1)


def contrast(g, amount=1.0):
    return np.clip((g - 0.5) * amount + 0.5, 0, 1)


def gamma(g, value=1.0):
    return np.clip(g, 0, 1) ** value


def autocontrast(g, lo=1.0, hi=1.0):
    """Percentile black/white point stretch."""
    a, b = np.percentile(g, lo), np.percentile(g, 100 - hi)
    if b <= a:
        return g
    return np.clip((g - a) / (b - a), 0, 1)


def unsharp(g, radius=1.0, amount=1.0):
    return np.clip(g + amount * (g - gaussian_blur(g, radius)), 0, 1)


def localcontrast(g, radius=12.0, amount=0.7):
    """Large-radius unsharp == local-contrast / clarity boost."""
    return unsharp(g, radius, amount)


def equalize(g, bins=256):
    h, _ = np.histogram(g, bins=bins, range=(0, 1))
    cdf = np.cumsum(h).astype(np.float64)
    cdf /= cdf[-1]
    idx = np.clip((g * (bins - 1)).astype(int), 0, bins - 1)
    return cdf[idx]


def clahe(g, tiles=8, clip=3.0, bins=256):
    """Contrast-limited adaptive histogram equalization with bilinear blending."""
    H, W = g.shape
    ty, tx = tiles, tiles
    th, tw = H / ty, W / tx
    luts = np.zeros((ty, tx, bins))
    q = np.clip((g * (bins - 1)).astype(int), 0, bins - 1)
    for j in range(ty):
        for i in range(tx):
            blk = q[int(j * th):int((j + 1) * th), int(i * tw):int((i + 1) * tw)]
            h = np.bincount(blk.ravel(), minlength=bins).astype(np.float64)
            limit = clip * h.sum() / bins
            excess = np.maximum(h - limit, 0).sum()
            h = np.minimum(h, limit) + excess / bins
            cdf = np.cumsum(h)
            luts[j, i] = cdf / cdf[-1]
    ys = np.clip((np.arange(H) / th) - 0.5, 0, ty - 1)
    xs = np.clip((np.arange(W) / tw) - 0.5, 0, tx - 1)
    j0 = np.floor(ys).astype(int); i0 = np.floor(xs).astype(int)
    j1 = np.minimum(j0 + 1, ty - 1); i1 = np.minimum(i0 + 1, tx - 1)
    fy = (ys - j0)[:, None]; fx = (xs - i0)[None, :]
    out = (luts[j0[:, None], i0[None, :], q] * (1 - fy) * (1 - fx)
           + luts[j0[:, None], i1[None, :], q] * (1 - fy) * fx
           + luts[j1[:, None], i0[None, :], q] * fy * (1 - fx)
           + luts[j1[:, None], i1[None, :], q] * fy * fx)
    return np.clip(out, 0, 1)


OPS = {fn.__name__: fn for fn in
       (brightness, contrast, gamma, autocontrast, unsharp, localcontrast,
        equalize, clahe)}


def apply_tone(g, ops):
    """ops: list of {'op': name, ...params}."""
    for spec in ops or []:
        spec = dict(spec)
        name = spec.pop("op")
        g = OPS[name](g, **spec)
    return g
