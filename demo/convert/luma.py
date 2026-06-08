"""Color -> monochrome mapping (switchable). Linear-correct by default."""
import numpy as np

from .spaces import srgb_to_linear, linear_to_srgb

WEIGHTS = {
    "rec709": (0.2126, 0.7152, 0.0722),
    "rec601": (0.299, 0.587, 0.114),
    "average": (1 / 3, 1 / 3, 1 / 3),
    "max": None,   # value channel (max of RGB)
}


def to_gray(img, mode="rec709", linear=True, invert=False):
    img = np.asarray(img, dtype=np.float64)
    if img.ndim == 2:
        g = img.copy()
    else:
        rgb = img[..., :3]
        if mode == "max":
            g = rgb.max(axis=-1)
        else:
            w = np.array(WEIGHTS[mode])
            if linear:
                g = linear_to_srgb(srgb_to_linear(rgb) @ w)
            else:
                g = rgb @ w
    if invert:
        g = 1.0 - g
    return np.clip(g, 0.0, 1.0)
