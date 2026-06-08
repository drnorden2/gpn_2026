"""Shared glue for the unified box clients (Computer 2).

Imports the three reference clients as the single source of truth -- we do NOT
re-derive their wire formats here:
  - boxstream.viewer  : braille render() + the cell-bit layout
  - boxaudio.player   : BXA1 header parse + peak_rms + recv_exact
  - boxkeys.keymap    : the real KBD_KEYS name->code table

They live as scripts (not a package), so we add their dirs to sys.path and import
by module name. Also exposes the one thing the GUI needs that viewer.py only
implies: decode a 2000-byte page into a 160x100 mono bitmap, using the EXACT
same cell-bit layout viewer.py maps to braille dots (bit = row*2 + col,
row 0..3, col 0..1).
"""
import importlib
import socket
import sys
from pathlib import Path

VIRTVGA = Path(__file__).resolve().parent.parent          # virtvga/
REPO = VIRTVGA.parent                                      # compaq-portable/
for _sub in ("boxstream", "boxaudio", "boxkeys"):
    p = str(VIRTVGA / _sub)
    if p not in sys.path:
        sys.path.insert(0, p)
# demo/render.py is THE single shader ("what the Portable III shows") -- the live
# renderer must use the SAME one as the offline player, not a private blit.
_demo = str(REPO / "demo")
if _demo not in sys.path:
    sys.path.insert(0, _demo)

# Reference clients -- imported, not duplicated.
viewer = importlib.import_module("viewer")        # boxstream/viewer.py
player = importlib.import_module("player")        # boxaudio/player.py
keymap = importlib.import_module("keymap")        # boxkeys/keymap.py
proto = importlib.import_module("box_proto")      # boxstream/box_proto.py (BXV2)
render = importlib.import_module("render")         # demo/render.py (THE shader)

# Re-export the pieces clients use.
COLS, ROWS = viewer.COLS, viewer.ROWS             # 80, 25
FRAME_BYTES = viewer.FRAME_BYTES                  # 2000 (graphics box page)
braille_render = viewer.render                    # bytes -> braille string
text_render = viewer.render_text                  # 4000-byte char+attr -> chars

# BXV2 framing (single source of truth = box_proto).
GREETING = proto.GREETING                          # b"BXV2"
read_greeting = proto.read_greeting
read_frame = proto.read_frame
TEXT_BYTES = proto.TEXT_BYTES                       # 4000
SHADED_BYTES = proto.SHADED_BYTES                   # 4000 char+attr (box+amber level)
KIND_GRAPHICS = "G"
KIND_TEXT = "T"
KIND_SHADED = "S"


def render_rgb(kind, payload, geometry="x4", look="plasma"):
    """Frame payload -> RGB ndarray via the ONE shader (demo/render.py), the same
    expansion the player + hardware use. 'S' (shaded) -> per-cell amber half-cell
    intensity; 'G' (1-bit) -> bilevel. Caller blits the result."""
    cfg = render.RenderConfig(
        geometry=geometry,
        shading="halfcell" if kind == KIND_SHADED else "bilevel",
        look=look)
    if kind == KIND_SHADED:
        return render.render_vram(payload, cfg)      # splits char/attr internally
    return render.render_frame(payload, None, cfg)   # 1-bit box page

parse_audio_header = player.parse_header          # 12-byte BXA1 -> (rate,bits,ch)
peak_rms = player.peak_rms
AUDIO_HEADER_LEN = player.HEADER_LEN              # 12
AUDIO_MAGIC = player.MAGIC                         # b"BXA1"

KBD = keymap.KBD                                   # name -> wire code

# Pixel grid the boxstream represents: each cell is 2 wide x 4 tall mono dots,
# 80x25 cells -> 160x100 pixels.
PIX_W = COLS * 2          # 160
PIX_H = ROWS * 4          # 100

# Cell bit index for pixel (px, py) within the full 160x100 image:
#   col = px & 1 (0..1), row = py & 3 (0..3); bit = row*2 + col -- the SAME
#   layout viewer.py keys its braille map on (_CELL_BIT_TO_BRAILLE_BIT indices).
KEYS_MAGIC = b"BXK1"
FLAG_PRESSED = 0x01


def recv_exact(sock: socket.socket, n: int) -> bytes:
    """Blocking read of exactly n bytes (reused by every stream thread)."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("stream closed before %d bytes" % n)
        buf += chunk
    return bytes(buf)


def connect_retry(host, port, what, timeout_total=8.0):
    """Connect with bounded retry. Fails HARD (no silent fallback) if the
    server never comes up -- a clear error pointing at the missing stream."""
    import time
    deadline = time.monotonic() + timeout_total
    last = None
    while time.monotonic() < deadline:
        try:
            s = socket.create_connection((host, port), timeout=2.0)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return s
        except OSError as e:
            last = e
            time.sleep(0.2)
    raise ConnectionError(
        "%s stream: could not connect to %s:%d after %.0fs (%s). Is the host "
        "running play-host.sh / doom-all.conf?" % (what, host, port,
                                                   timeout_total, last))


def decode_frame_to_pixels(frame: bytes):
    """Decode a 2000-byte box page into a flat 160x100 list of 0/1 ints
    (row-major, y*PIX_W + x). Uses the viewer.py cell-bit layout exactly."""
    pix = bytearray(PIX_W * PIX_H)
    for cy in range(ROWS):
        base_y = cy * 4
        rowbytes = frame[cy * COLS:(cy + 1) * COLS]
        for cx in range(COLS):
            b = rowbytes[cx]
            if not b:
                continue
            base_x = cx * 2
            for r in range(4):
                for c in range(2):
                    if b & (1 << (r * 2 + c)):
                        pix[(base_y + r) * PIX_W + (base_x + c)] = 1
    return pix
