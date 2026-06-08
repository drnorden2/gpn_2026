"""Caption track: parse a caption file and bake centered ASCII captions onto a
half-font char/attr page.

Caption file format (UTF-8, '#' comments, blank lines ignored):

    # start end  text
    10  70   This is the Construct.
    80  150  @22 It's our loading program.

  start, end : inclusive 0-based frame numbers the caption is shown for.
  text       : the caption; an optional leading '@<row>' picks the text row
               (default = ROWS-2, i.e. a subtitle near the bottom).

The caption is centered and laid on a CLEARED (black) span so amber letters stay
legible over the bright box image — only the span the words occupy (plus one cell of
padding each side) is cleared, the rest of the row keeps the picture.
"""
import numpy as np

from .halffont import TEXT_ATTR

COLS, ROWS = 80, 25
DEFAULT_ROW = ROWS - 2     # row 23 — subtitle band near the bottom
PAD = 1                    # cells of black padding each side of the text
SPACE = 0x20               # ROM blank glyph -> a black cell under TEXT_ATTR


def parse(path):
    """Caption file -> list of (start, end, text, row), sorted by start frame."""
    cues = []
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            parts = s.split(None, 2)
            if len(parts) < 3:
                raise ValueError(f"caption line needs 'start end text': {raw!r}")
            start, end, text = int(parts[0]), int(parts[1]), parts[2]
            row = DEFAULT_ROW
            if text.startswith("@"):
                tag, _, rest = text[1:].partition(" ")
                row, text = int(tag), rest
            cues.append((start, end, text, row))
    return sorted(cues, key=lambda c: c[0])


def active(cues, frame):
    return [c for c in cues if c[0] <= frame <= c[1]]


def _ascii(text):
    """Caption text -> printable 7-bit codes (non-ASCII -> '?'), clamped to COLS."""
    return [ord(ch) if 32 <= ord(ch) < 127 else ord("?") for ch in text][:COLS]


def overlay(char, attr, cues, frame):
    """char, attr: (ROWS, COLS) uint8 half-font page. Bake the captions active at
    `frame`; returns NEW (char, attr) arrays (inputs untouched)."""
    char = np.array(char, np.uint8, copy=True).reshape(ROWS, COLS)
    attr = np.array(attr, np.uint8, copy=True).reshape(ROWS, COLS)
    for start, end, text, row in active(cues, frame):
        if not 0 <= row < ROWS:
            raise ValueError(f"caption row {row} out of range 0..{ROWS - 1}")
        codes = _ascii(text)
        col0 = max(0, (COLS - len(codes)) // 2)
        lo = max(0, col0 - PAD)
        hi = min(COLS, col0 + len(codes) + PAD)
        char[row, lo:hi] = SPACE          # clear a black strip behind the words
        attr[row, lo:hi] = TEXT_ATTR
        for i, code in enumerate(codes):
            char[row, col0 + i] = code     # amber ASCII letters
    return char, attr
