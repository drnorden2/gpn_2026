#!/usr/bin/env /usr/bin/python3
"""Mac-side preview of a .CAP captioned movie — faithful render of what the text-mode
player shows: box cells expand from their pattern (with inverse-video), text cells are
rasterized as 8x16 letters. Box expansion is exact; the letter shapes are a monospace
APPROXIMATION of the hardware ROM CP437 font (the real player uses the actual ROM
glyphs, untouched in codes 0..127) — fine for verifying placement/timing/legibility.

  caption/preview.py movie build/matrix_capt.cap out.mp4 [--look plasma|mono] [--fps 14]
  caption/preview.py frame build/matrix_capt.cap out.png --n 40 [--look ...]

Run with /usr/bin/python3 (numpy + PIL).
"""
import argparse
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import render
from caption.halffont import GLYPH_BASE

COLS, ROWS = 80, 25
CW, CH = 8, 16                      # cell pixels at x4 geometry (80*8=640, 25*16=400)
_FONT_PATHS = ["/System/Library/Fonts/Supplemental/Courier New.ttf",
               "/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Monaco.ttf"]


def _font():
    for p in _FONT_PATHS:
        if os.path.exists(p):
            return ImageFont.truetype(p, 14)
    raise SystemExit("no monospace system font found for the preview")


_GLYPH = {}


def _letter(code, font):
    """ASCII code -> (16,8) float mask, 1.0 on strokes. Cached."""
    if code in _GLYPH:
        return _GLYPH[code]
    img = Image.new("L", (CW, CH), 0)
    ImageDraw.Draw(img).text((CW / 2, CH / 2 - 1), chr(code), fill=255,
                             font=font, anchor="mm")
    m = (np.asarray(img, np.float32) / 255.0 > 0.4).astype(np.float32)
    _GLYPH[code] = m
    return m


def render_page(page, look="plasma"):
    """4000-byte half-font char/attr page -> (400,640,3) RGB (the player's output).

    Handles all attr variants produced by the project encoders:
      0x07  full normal    fg=full amber, bg=black
      0x08  dim normal     fg=dim  amber, bg=black  (encode_halfshade.py)
      0x0F  dim normal     fg=dim  amber, bg=black  (halffont / captioned encoder)
      0x70  full inverse   bg=full amber, fg=black  (ATTR_INVERSE)
      0x80  dim inverse    bg=dim  amber, fg=black  (encode_halfshade.py)
      0x00  off            all black
    """
    # attr -> (cell_intensity, is_inverse)
    _CELL = {
        0x07: (1.0, False),
        0x08: (0.5, False),
        0x0F: (0.5, False),
        0x70: (1.0, True),
        0x80: (0.5, True),
        0x00: (0.0, False),
    }
    arr = np.frombuffer(page, np.uint8)[: COLS * ROWS * 2].reshape(ROWS, COLS, 2)
    char, attr = arr[:, :, 0], arr[:, :, 1]
    inten = np.zeros((ROWS * CH, COLS * CW), np.float32)
    font = _font()
    for cy in range(ROWS):
        for cx in range(COLS):
            c, a = int(char[cy, cx]), int(attr[cy, cx])
            y0, x0 = cy * CH, cx * CW
            if c < GLYPH_BASE:                                  # ASCII caption cell
                inten[y0:y0 + CH, x0:x0 + CW] = _letter(c, font)
                continue
            cell_int, inv = _CELL.get(a, (1.0, False))
            if cell_int == 0.0:
                continue                                        # off: leave black
            canon = c - GLYPH_BASE
            pat = (255 - canon) if inv else canon               # complement for inverse
            for bit in range(8):                               # box cell: 2x4 boxes
                if (pat >> bit) & 1:
                    by, bx = (bit >> 1) * 4, (bit & 1) * 4
                    inten[y0 + by:y0 + by + 4, x0 + bx:x0 + bx + 4] = cell_int
    return render._colorize(inten, look=look)


def read_cap(path):
    d = open(path, "rb").read()
    if d[:4] != b"PXM1":
        raise ValueError("not a PXM1 movie")
    count, fb = d[4] | (d[5] << 8), d[6] | (d[7] << 8)
    if fb != COLS * ROWS * 2:
        raise ValueError(f"not a .CAP page movie (frame_bytes={fb}, want {COLS * ROWS * 2})")
    return [d[8 + i * fb: 8 + (i + 1) * fb] for i in range(count)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["movie", "frame"])
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--look", default="plasma", choices=["plasma", "mono"])
    ap.add_argument("--fps", type=int, default=14)
    ap.add_argument("--n", type=int, default=0, help="frame index for 'frame' mode")
    a = ap.parse_args()
    pages = read_cap(a.src)
    if a.mode == "frame":
        Image.fromarray(render_page(pages[a.n], a.look)).save(a.out)
        print(f"wrote {a.out}  frame {a.n}/{len(pages)}  ({a.look})")
        return
    h, w = render_page(pages[0], a.look).shape[:2]
    p = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{w}x{h}", "-r", str(a.fps), "-i", "-",
         *(["-pix_fmt", "yuv420p"] if a.out.endswith(".mp4") else []), a.out],
        stdin=subprocess.PIPE)
    for pg in pages:
        p.stdin.write(render_page(pg, a.look).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    print(f"wrote {a.out}  {w}x{h}  {len(pages)} frames  ({a.look})")


if __name__ == "__main__":
    main()
