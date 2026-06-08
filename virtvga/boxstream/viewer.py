#!/usr/bin/env python3
"""Live terminal viewer for the DOSBox box-pixel stream (BXV2, mode-aware).

Connects to the boxstream TCP server, reads the BXV2 greeting + typed frames
(see box_proto.py), and renders each frame in the terminal:

  GRAPHICS ('G'): 2000-byte box page -> Unicode Braille. A Braille cell is itself
                  a 2-wide x 4-tall dot grid, so every box maps 1:1 to a dot and
                  the 160x100 image shows at full fidelity in an 80x25 grid.
  TEXT     ('T'): 4000-byte char+attr page -> the REAL characters printed
                  directly (CP437 high bytes mapped to Unicode). This is the
                  "when in text mode we transfer the normal text" path.

Usage: viewer.py [--host H] [--port P] [--once]
"""
import argparse
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import box_proto as P  # noqa: E402

COLS, ROWS = 80, 25
FRAME_BYTES = COLS * ROWS  # 2000 (graphics box page)

# Our cell bit (bit = row*2 + col) -> Braille dot bit (offset from U+2800).
# Braille dots are numbered  1 4 / 2 5 / 3 6 / 7 8  with dot N at bit N-1.
_CELL_BIT_TO_BRAILLE_BIT = {0: 0, 1: 3, 2: 1, 3: 4, 4: 2, 5: 5, 6: 6, 7: 7}

# Precompute byte -> Braille character for all 256 patterns.
_BRAILLE = []
for _n in range(256):
    _dots = 0
    for _bit in range(8):
        if _n & (1 << _bit):
            _dots |= 1 << _CELL_BIT_TO_BRAILLE_BIT[_bit]
    _BRAILLE.append(chr(0x2800 + _dots))


def render(frame: bytes) -> str:
    """Render a 2000-byte GRAPHICS box page as braille (unchanged from BXV1)."""
    lines = []
    for cy in range(ROWS):
        row = frame[cy * COLS:(cy + 1) * COLS]
        lines.append("".join(_BRAILLE[b] for b in row))
    return "\n".join(lines)


def render_text(page: bytes) -> str:
    """Render a 4000-byte TEXT char+attr page as the real characters. Decodes
    each char byte from CP437 so box-drawing chars show; attributes ignored in
    a plain terminal (colour would need ANSI SGR per cell)."""
    lines = []
    for cy in range(P.TEXT_ROWS):
        chars = bytes(page[(cy * P.TEXT_COLS + cx) * 2]
                      for cx in range(P.TEXT_COLS))
        lines.append(chars.decode("cp437"))
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=6400)
    ap.add_argument("--once", action="store_true",
                    help="render a single frame and exit")
    args = ap.parse_args()

    with socket.create_connection((args.host, args.port)) as sock:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        P.read_greeting(sock)
        sys.stdout.write("\x1b[2J")  # clear once; thereafter just home the cursor
        try:
            while True:
                kind, payload = P.read_frame(sock)
                body = render(payload) if kind == "G" else render_text(payload)
                sys.stdout.write("\x1b[H" + body + "\n")
                sys.stdout.flush()
                if args.once:
                    return 0
        except (KeyboardInterrupt, ConnectionError) as e:
            sys.stdout.write("\x1b[?25h\n")
            if isinstance(e, ConnectionError):
                print(e, file=sys.stderr)
            return 0


if __name__ == "__main__":
    sys.exit(main())
