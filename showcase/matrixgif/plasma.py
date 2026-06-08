"""Turn the 1-bit box-pixel framebuffer into an amber gas-plasma screen image.

Input is convert.preview_gray() output — i.e. exactly what boxlib renders from
the 2000-byte DOS frame (what PLAYER.EXE puts in the Portable III's VRAM). We
only recolor it amber and add plasma texture; we never change the pixels."""
import numpy as np
from PIL import Image, ImageFilter

# Compaq Portable III amber/orange gas-plasma
LIT = (255, 146, 18)
DIM = (16, 5, 0)


def colorize(gray, lit=LIT, dim=DIM, glow=True, scanlines=True):
    """gray (H,W) uint8 {0,255} -> amber plasma RGB image (PIL)."""
    g = (np.asarray(gray, dtype=np.float32) / 255.0)[..., None]   # 0/1 mask
    lit_a = np.array(lit, np.float32)
    dim_a = np.array(dim, np.float32)
    rgb = dim_a[None, None, :] + g * (lit_a - dim_a)[None, None, :]
    if scanlines:
        rgb[1::2, :, :] *= 0.80                       # plasma row texture
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")
    if glow:
        bloom = np.asarray(img.filter(ImageFilter.GaussianBlur(2.4)), np.float32)
        img = Image.fromarray(
            np.clip(np.asarray(img, np.float32) + 0.5 * bloom, 0, 255)
            .astype(np.uint8), "RGB")
    return img
