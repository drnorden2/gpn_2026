"""Half-font cell mapping — the single source of truth shared by the .CAP encoder,
the preview renderer, and the C player's font layout (textplayer.c/playcpq.c).

A box cell encodes 8 sub-pixels (2x4) => 256 patterns. Pattern N and its bitwise
complement 255-N are visual inverses, and in text mode the attribute byte already
chooses fg/bg, so ONE glyph shown two ways covers a {N, 255-N} pair. Since 255 is
odd, exactly one member of every pair lies in 0..127 (the canonical glyph). We store
it at character slot 128+canon, leaving slots 0..127 for the ROM ASCII font.

  canon(p) = min(p, 255-p)            in 0..127
  char(p)  = 128 + canon(p)           box glyphs occupy 128..255
  attr(p)  = 0x07 (normal) if p<128   amber-on-black, shows canon == p
             0x70 (inverse) if p>=128 black-on-amber, shows complement == p

The C font must mirror this: slot (128+c) holds the glyph for box pattern c, so the
player writes char/attr straight to B800 and the hardware font does the expansion.
0x70 keeps bit 7 (CGA blink) clear, so it is blink-safe.
"""
import numpy as np

GLYPH_BASE = 0x80     # box glyphs occupy character codes 128..255
ATTR_NORMAL = 0x07    # fg amber, bg black  -> glyph shows its pattern as-is
ATTR_INVERSE = 0x70   # fg black, bg amber  -> glyph shows the complement (bit 7 clear)
TEXT_ATTR = 0x07      # ASCII caption cells: amber letters on black


def pattern_to_cell(patterns):
    """uint8 box patterns (any shape) -> (char, attr) uint8 arrays, half-font."""
    p = np.asarray(patterns, np.uint8).astype(np.int32)
    canon = np.minimum(p, 255 - p)
    char = (GLYPH_BASE + canon).astype(np.uint8)
    attr = np.where(p < 128, ATTR_NORMAL, ATTR_INVERSE).astype(np.uint8)
    return char, attr


def cell_to_pattern(char, attr):
    """Inverse, for box cells only (char >= 128): half-font (char,attr) -> box pattern."""
    c = np.asarray(char, np.int32) - GLYPH_BASE
    inv = np.asarray(attr, np.int32) == ATTR_INVERSE
    return np.where(inv, 255 - c, c).astype(np.uint8)


def is_text_cell(char):
    """A cell carrying a ROM ASCII glyph (caption text) rather than a box glyph."""
    return np.asarray(char, np.uint8) < GLYPH_BASE


def box_glyphs_128(lut_1bpp):
    """The 128 box glyphs (codes 128..255) the C player must upload, as a flat
    128*16 byte table: slot offset c*16 holds the 8x16 glyph for box pattern c
    (c in 0..127). `lut_1bpp` is boxlib.lut_1bpp() (256x16). Slots 0..127 stay ROM."""
    out = bytearray(128 * 16)
    for c in range(128):
        for r in range(16):
            out[c * 16 + r] = lut_1bpp[c][r]
    return bytes(out)
