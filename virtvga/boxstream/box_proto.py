#!/usr/bin/env python3
"""BXV2 wire protocol -- the Python mirror of box_proto.h.

SINGLE SOURCE OF TRUTH for the framing on the Python side. viewer.py and every
:6400 consumer (boxclient/_common.py, the tests) import the greeting + the typed
frame reader from here, so the format is defined once.

On connect the server sends a 4-byte greeting b"BXV2", then a stream of typed
frames. Each frame is a 4-byte header [type:u8][kind:u8][len:u16-LE] followed by
`len` payload bytes:

  GRAPHICS ('G'): 2000-byte box page (80x25 cells, one byte per 2x4 box).
  TEXT     ('T'): 4000-byte char+attr page (char,attr,... exactly as in B800).
"""
import socket

GREETING = b"BXV2"
GREETING_LEN = 4
HEADER_LEN = 4

KIND_GRAPHICS = ord("G")
KIND_TEXT = ord("T")
KIND_SHADED = ord("S")

GRAPHICS_BYTES = 2000          # 80x25 box page
TEXT_COLS = 80
TEXT_ROWS = 25
TEXT_BYTES = TEXT_COLS * TEXT_ROWS * 2   # 4000
SHADED_BYTES = TEXT_BYTES                # 4000 char+attr (box pattern + amber level)


def recv_exactly(sock: socket.socket, n: int) -> bytes:
    """Blocking read of exactly n bytes. Raises ConnectionError on early close."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("stream closed after %d/%d bytes" % (len(buf), n))
        buf.extend(chunk)
    return bytes(buf)


def read_greeting(sock: socket.socket) -> None:
    """Read + verify the 4-byte BXV2 greeting. Fails hard on mismatch (no
    silent fallback to the old headerless format)."""
    g = recv_exactly(sock, GREETING_LEN)
    if g != GREETING:
        raise ConnectionError(
            "bad boxstream greeting %r (expected %r). Old BXV1 server?"
            % (g, GREETING))


def read_frame(sock: socket.socket):
    """Read one typed frame after the greeting. Returns (kind, payload) where
    kind is 'G' or 'T' (str) and payload is the raw bytes. Fails hard on a
    malformed header / unknown kind / wrong length."""
    hdr = recv_exactly(sock, HEADER_LEN)
    kind = hdr[1]
    length = hdr[2] | (hdr[3] << 8)
    if kind == KIND_GRAPHICS:
        if length != GRAPHICS_BYTES:
            raise ConnectionError("G frame len %d != %d" % (length, GRAPHICS_BYTES))
        return "G", recv_exactly(sock, length)
    if kind == KIND_TEXT:
        if length != TEXT_BYTES:
            raise ConnectionError("T frame len %d != %d" % (length, TEXT_BYTES))
        return "T", recv_exactly(sock, length)
    if kind == KIND_SHADED:
        if length != SHADED_BYTES:
            raise ConnectionError("S frame len %d != %d" % (length, SHADED_BYTES))
        return "S", recv_exactly(sock, length)
    raise ConnectionError("unknown frame kind %d" % kind)
