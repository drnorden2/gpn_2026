"""sRGB <-> linear-light conversion. Dithering and downscale are gamma-correct
only when done in linear light (see VIDEO.md research notes)."""
import numpy as np


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def to_space(g, space):
    """Perceptual gray [0,1] -> working space for resample/dither."""
    if space == "linear":
        return srgb_to_linear(g)
    if space == "perceptual":
        return np.asarray(g, dtype=np.float64)
    raise ValueError(f"unknown space {space!r}")
