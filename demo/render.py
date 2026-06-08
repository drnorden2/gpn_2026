#!/usr/bin/env /usr/bin/python3
"""Mac-side renderer for the Compaq box-pixel display -- the single source of
truth for "what the Portable III shows". Run on the Mac in two roles:

  1. generate a video      render_movie(MOVIE.BIN, cfg) -> .mp4/.gif
  2. virtual VGA card       render_frame(box[,attrs], cfg) -> RGB image
       feed it MOVIE.BIN frames for preview, or a live B800 text-VRAM dump
       captured off the Compaq (render_vram) for remote viewing -- it does the
       exact byte->pixel expansion the hardware font/LUT does.

Mix-and-match strategies via RenderConfig (the consolidation point that replaces
boxlib.render_fb / render_fb_1bpp / unpack_1bpp_to_gray / convert.pack.preview_gray):

  geometry : "x2" (320x200, mode-13h preview) | "x4" (640x400, mode-40h / text-font)
  shading  : "bilevel" (1-bit) | "halfcell"  (per-cell brightness from attribute byte)
  look     : "mono" (grayscale) | "plasma" (amber-on-dark, the real panel look)

Needs numpy + PIL -> run with /usr/bin/python3 (Homebrew python lacks numpy here).

CLI:
  render.py movie MOVIE.BIN out.mp4 [--geom x4] [--look plasma] [--shade bilevel] [--fps 15]
  render.py frame FRAME.BIN out.png [opts]        # raw 2000-byte box frame
  render.py vram  DUMP.BIN  out.png [opts]        # 4000-byte B800 text VRAM (char+attr)
"""
import argparse
import subprocess
from dataclasses import dataclass

import numpy as np
from PIL import Image

COLS, ROWS = 80, 25            # text cells
W, H = COLS * 2, ROWS * 4      # 160 x 100 sub-pixels
FRAMEB = COLS * ROWS           # 2000

PLASMA_BG = np.array([8, 3, 0], np.float32)      # the panel's faint background glow
PLASMA_FG = np.array([255, 150, 20], np.float32)  # amber "on" pixel

# Amber intensity palette for the per-cell "colours" carried in the text attribute
# byte. Each entry is a FULL attribute byte (NOT just a nibble) with the BACKGROUND
# nibble forced to 0 == black, so CGA bit 7 (the BLINK bit) is NEVER set.
#   0x00 = off, 0x0F = DIM amber (fg=F, bit3=1), 0x07 = FULL amber (fg=7, bit3=0).
# HARDWARE-CONFIRMED 2026-06-07: in port-23C6h half-intensity mode the plasma renders
# the foreground box-pixels at exactly TWO intensities over a BLACK background == 3
# levels total. POLARITY (settled on real glass via the Matrix clip: Neo's mid-tone skin
# must be DARKER than the white-room background): the intensity bit DIMS (seasip
# half-intensity sense) -> fg=7 (bit3=0) is the BRIGHT/full level, fg=F (bit3=1) is the
# DIM level. (An intermediate note had this flipped, which made skin glow brighter than
# the bright room.) A 4th level / lit BACKGROUND needs a non-zero high nibble -> sets
# bit 7 -> the cell BLINKS, so we never touch the high nibble.
PALETTE = [(0x00, 0.00), (0x0F, 0.50), (0x07, 1.00)]   # (attr_byte, intensity): off/dim/full
# CGA nibble -> intensity for the generic live-screen-dump decode (~CGA luminance).
_NIB_INT = np.array([0.00, 0.25, 0.35, 0.45, 0.20, 0.30, 0.40, 0.66,
                     0.33, 0.50, 0.60, 0.70, 0.45, 0.60, 0.85, 1.00], np.float32)
# Foreground-nibble -> intensity under 23C6h half-intensity mode. On this panel the
# intensity bit DIMS (seasip half-intensity). Only 0/7/F occur in our shaded encoding.
_FG_HALF = _NIB_INT.copy()
_FG_HALF[0x7] = 1.00      # fg 7  -> FULL amber (bit3=0)
_FG_HALF[0xF] = 0.50      # fg F  -> dim/half amber (bit3=1 -> half-intensity)
_FG_HALF[0x0] = 0.00      # fg 0  -> off


def attr_encode(fg_lvl, bg_lvl=0):
    """level index -> attribute byte. The plasma lights box-pixels at ONE intensity per
    cell over a BLACK background (a non-black bg needs bit 7 = blink), so the background
    level is ignored -- the attribute IS the foreground level's blink-free byte."""
    return PALETTE[fg_lvl][0]


@dataclass
class RenderConfig:
    geometry: str = "x4"       # x2 | x4
    shading: str = "bilevel"   # bilevel | halfcell
    look: str = "plasma"       # plasma | mono


# --- core expansion: box bytes -> sub-pixel intensity (H x W, 0..1) ---------

def _subbits(box):
    """2000 box bytes -> (100,160) {0,1}. bit = subrow*2 + subcol."""
    b = np.frombuffer(box, np.uint8)[:FRAMEB].reshape(ROWS, COLS)
    out = np.zeros((H, W), np.float32)
    for sy in range(4):
        for sx in range(2):
            out[sy::4, sx::2] = (b >> (sy * 2 + sx)) & 1
    return out


def _intensity(box, attrs, cfg):
    on = _subbits(box)                                   # (100,160) 0/1
    if cfg.shading == "halfcell" and attrs is not None:
        # attribute byte -> per-cell foreground (boxes) and background intensity
        a = np.frombuffer(attrs, np.uint8)[:FRAMEB].reshape(ROWS, COLS)
        fg = _FG_HALF[a & 0x0F]                          # half-intensity panel model
        bg = _FG_HALF[(a >> 4) & 0x0F]                   # bg nibble is 0 in our encoding
        fg = np.repeat(np.repeat(fg, 4, 0), 2, 1)        # cell -> sub-pixel
        bg = np.repeat(np.repeat(bg, 4, 0), 2, 1)
        return on * fg + (1.0 - on) * bg
    return on                                            # bilevel: on=1, off=0


def _colorize(inten, look):
    if look == "mono":
        g = (inten * 255).astype(np.uint8)
        return np.stack([g, g, g], -1)
    rgb = PLASMA_BG + (PLASMA_FG - PLASMA_BG) * inten[..., None]
    return rgb.clip(0, 255).astype(np.uint8)


def render_frame(box, attrs=None, cfg=RenderConfig()):
    """One frame -> RGB ndarray (the virtual-VGA primitive)."""
    inten = _intensity(box, attrs, cfg)
    bpx = 2 if cfg.geometry == "x2" else 4
    inten = np.repeat(np.repeat(inten, bpx, 0), bpx, 1)
    return _colorize(inten, look=cfg.look)


def render_vram(b800, cfg):
    """4000-byte B800 text VRAM (char,attr interleaved) -> RGB. The virtual VGA
    card for the Compaq's live text screen: char byte == box pattern, attribute
    byte == per-cell brightness (used when shading=halfcell)."""
    arr = np.frombuffer(b800, np.uint8)[: FRAMEB * 2]
    box = arr[0::2].tobytes()
    attrs = arr[1::2].tobytes()
    return render_frame(box, attrs, cfg)


# --- movie I/O --------------------------------------------------------------

def read_movie(path):
    d = open(path, "rb").read()
    if d[:4] != b"PXM1":
        raise ValueError("not a PXM1 movie")
    count = d[4] | (d[5] << 8)
    fb = d[6] | (d[7] << 8)
    off, out = 8, []
    for _ in range(count):
        chunk = d[off:off + fb]; off += fb
        if fb >= FRAMEB * 2:                              # interleaved char,attr text page
            arr = np.frombuffer(chunk, np.uint8)[:FRAMEB * 2]
            out.append((arr[0::2].tobytes(), arr[1::2].tobytes()))
        else:
            out.append((chunk[:FRAMEB], None))
    return out


def render_movie(movie, out, cfg=RenderConfig(), fps=15):
    frames = read_movie(movie)
    h, w = render_frame(*frames[0], cfg=cfg).shape[:2]
    p = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
         *( ["-pix_fmt", "yuv420p"] if out.endswith(".mp4") else [] ), out],
        stdin=subprocess.PIPE)
    assert p.stdin is not None
    for box, attrs in frames:
        p.stdin.write(render_frame(box, attrs, cfg=cfg).tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return w, h, len(frames)


# --- CLI --------------------------------------------------------------------

def _cfg(a):
    return RenderConfig(geometry=a.geom, shading=a.shade, look=a.look)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["movie", "frame", "vram"])
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--geom", default="x4", choices=["x2", "x4"])
    ap.add_argument("--shade", default="bilevel", choices=["bilevel", "halfcell"])
    ap.add_argument("--look", default="plasma", choices=["plasma", "mono"])
    ap.add_argument("--fps", type=int, default=15)
    a = ap.parse_args()
    cfg = _cfg(a)
    if a.mode == "movie":
        w, h, n = render_movie(a.src, a.out, cfg, a.fps)
        print(f"wrote {a.out}  {w}x{h}  {n} frames  ({cfg})")
    else:
        data = open(a.src, "rb").read()
        img = render_vram(data, cfg) if a.mode == "vram" else render_frame(data, None, cfg)
        Image.fromarray(img).save(a.out)
        print(f"wrote {a.out}  {img.shape[1]}x{img.shape[0]}  ({cfg})")


if __name__ == "__main__":
    main()
