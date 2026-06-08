"""Box-pixel captions for the SHADED format — the only way to get amber shading AND
subtitles in one frame on the Compaq plasma (the 23C6h register makes attribute bit 3
EITHER half-intensity shading OR alt-font text, never both, so crisp ROM text can't
coexist with shading). Here the caption is drawn into the picture itself as box-pixels
at FULL amber level: chunkier than ROM text, but real shaded amber.

  render_mask(text) -> (100,160) bool   caption rasterized into the box sub-pixel grid
  bake(page, mask)  -> 4000-byte page   clear the caption band to black, draw FULL boxes
"""
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 160, 100
COLS, ROWS = 80, 25
FULL = 0x07          # confirmed plasma polarity: 0x07 = full/bright, 0x0F = dim
OFF = 0x00
BAND_R0, BAND_R1 = 22, 24    # bottom 3 cell-rows = sub-rows 88..99 (subtitle band)

_FONTS = ["/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
          "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
          "/System/Library/Fonts/Supplemental/Courier New.ttf",
          "/System/Library/Fonts/Menlo.ttc"]


def _font(px):
    for p in _FONTS:
        if os.path.exists(p):
            return ImageFont.truetype(p, px)
    raise SystemExit("no caption font found")


def render_mask(text, scale=4, band_h=11, bottom_margin=2):
    """Caption text -> (100,160) bool, drawn centered in the bottom subtitle band."""
    cw, ch = W * scale, H * scale
    img = Image.new("L", (cw, ch), 0)
    d = ImageDraw.Draw(img)
    fnt = _font(band_h * scale)
    while d.textlength(text, font=fnt) > cw - 4 * scale and fnt.size > 6:
        fnt = _font(fnt.size - 2)
    tw = d.textlength(text, font=fnt)
    x = (cw - tw) / 2
    y = ch - (bottom_margin + band_h) * scale
    d.text((x, y), text, fill=255, font=fnt)
    small = np.asarray(img.resize((W, H), Image.LANCZOS), np.float32) / 255.0
    return small > 0.45


def bake(page_bytes, mask):
    """Bake a caption mask into a 4000-byte shaded char/attr page: the subtitle band is
    cleared to black, text strokes become FULL-level box-pixels (bright amber)."""
    a = np.frombuffer(page_bytes, np.uint8).reshape(ROWS, COLS, 2).copy()
    for cy in range(BAND_R0, BAND_R1 + 1):
        for cx in range(COLS):
            b = 0
            for sr in range(4):
                for sc in range(2):
                    if mask[cy * 4 + sr, cx * 2 + sc]:
                        b |= 1 << (sr * 2 + sc)
            a[cy, cx, 0] = b
            a[cy, cx, 1] = FULL if b else OFF
    return a.tobytes()
