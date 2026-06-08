"""Edge-protected washout / rotoscope stage.

Idea (JPEG-ish, but for a *smoother* 1-bit image, not compression): the eye reads
structure at the edges, so spend the dither budget there and CALM everything else.

  1. detect edges on the original (gradient magnitude)
  2. protect edges + a small `halo` (default 3 px) margin
  3. WASH OUT the unprotected interiors (blend toward a blurred/flat reference) so
     their 1-bit dither goes quiet
  4. (rotoscope) optionally burn the edge lines back in as hard "ink" -> crisp
     outlines + flat fills, the cel / "Take On Me" look

Bonus: washed-flat regions are near-constant frame-to-frame -> tiny deltas ->
**sparse transfers** (fewer of the 2000 box cells change per frame).
"""
import numpy as np
from PIL import Image, ImageFilter


def sobel_mag(g):
    """Normalized gradient magnitude (0..1) of a gray image (computed full-res)."""
    gy, gx = np.gradient(g.astype(np.float64))
    m = np.hypot(gx, gy)
    mx = float(m.max())
    return m / mx if mx > 0.0 else m


def dilate(mask, radius):
    """Binary dilation by `radius` px (4-neighbour, iterated) — the protect halo."""
    out = (mask > 0.5).astype(np.float64)
    for _ in range(int(radius)):
        out = np.maximum.reduce([out,
                                 np.roll(out, 1, 0), np.roll(out, -1, 0),
                                 np.roll(out, 1, 1), np.roll(out, -1, 1)])
    return out


def _blur(g, radius):
    im = Image.fromarray((np.clip(g, 0.0, 1.0) * 255.0).astype(np.uint8))
    im = im.filter(ImageFilter.GaussianBlur(float(radius)))
    return np.asarray(im, dtype=np.float64) / 255.0


def local_std(g, radius=2):
    """Local standard deviation — a 'detail/texture' map (high inside objects with
    tone, ~0 in flat regions)."""
    m = _blur(g, radius)
    m2 = _blur(g * g, radius)
    return np.sqrt(np.maximum(m2 - m * m, 0.0))


def washout(g, protect, strength=0.6, target="local", blur=2.0, posterize=0,
            detail_thresh=0.06, detail_radius=2):
    """Blend NON-protected pixels toward a calmer reference; protected pixels kept.

    target: 'local' (blurred self — removes high-freq texture, keeps tone),
            'white' (fade to bright), 'mean' (fade to global mean),
            'adaptive' (the object-dither mode: keep tone where there's DETAIL so
              the dither shows shading; snap FLAT low-detail regions to a solid
              0/1 so they don't dither to noise).
    posterize>1: quantize the reference to N flat levels (flat fills).
    """
    if target == "adaptive":
        flat = local_std(g, detail_radius) < detail_thresh   # low-detail = background/fills
        snapped = np.round(_blur(g, blur))                   # flat -> nearest solid (0/1)
        out = np.where(flat, snapped, g)                     # detailed -> keep tone (dither it)
        return np.where(protect > 0.5, g, out)               # edges keep their tone
    if target == "white":
        ref = np.ones_like(g)
    elif target == "mean":
        ref = np.full_like(g, float(g.mean()))
    else:
        ref = _blur(g, blur)
    if posterize and posterize > 1:
        ref = np.round(ref * (posterize - 1)) / (posterize - 1)
    washed = g * (1.0 - strength) + ref * strength
    return np.where(protect > 0.5, g, washed)


def ink(binary, edges, value=1):
    """Burn edge lines as hard pixels into a dithered frame (rotoscope outline)."""
    return np.where(edges > 0.5, np.uint8(value), binary).astype(np.uint8)
