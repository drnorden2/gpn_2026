#!/usr/bin/env python3
"""Inject keystrokes into the Compaq via KEYIN.COM (BIOS keyboard buffer).

Encode a spec into (ascii, scancode) pairs, write KEYS.BIN, have the Compaq pull
it and run KEYIN. Specials in braces: {ENTER} {ESC} {TAB} {BS} {UP} {DOWN}
{LEFT} {RIGHT} {F1}..{F10} {HOME} {END} {PGUP} {PGDN} {DEL}.

  build_keys("DIR{ENTER}") -> bytes ;  send_keys is used by the agentic driver
"""
from compaq_ctl import SHARE, send

MACIP = "172.20.10.11"

SPECIAL = {
    "ENTER": (0x0D, 0x1C), "ESC": (0x1B, 0x01), "BS": (0x08, 0x0E),
    "TAB": (0x09, 0x0F), "SPACE": (0x20, 0x39),
    "UP": (0x00, 0x48), "DOWN": (0x00, 0x50), "LEFT": (0x00, 0x4B),
    "RIGHT": (0x00, 0x4D), "HOME": (0x00, 0x47), "END": (0x00, 0x4F),
    "PGUP": (0x00, 0x49), "PGDN": (0x00, 0x51), "INS": (0x00, 0x52),
    "DEL": (0x00, 0x53),
    **{f"F{i}": (0x00, 0x3A + i) for i in range(1, 11)},
}
_LETTERS = {c: s for c, s in zip("abcdefghijklmnopqrstuvwxyz", [
    0x1E, 0x30, 0x2E, 0x20, 0x12, 0x21, 0x22, 0x23, 0x17, 0x24, 0x25, 0x26,
    0x32, 0x31, 0x18, 0x19, 0x10, 0x13, 0x1F, 0x14, 0x16, 0x2F, 0x11, 0x2D,
    0x15, 0x2C])}
_DIGITS = {c: 0x02 + i for i, c in enumerate("1234567890")}


def _scancode(ch):
    low = ch.lower()
    return _LETTERS.get(low, _DIGITS.get(low, 0x39 if ch == " " else 0))


def build_keys(spec):
    out = bytearray()
    i = 0
    while i < len(spec):
        if spec[i] == "{":
            j = spec.index("}", i)
            tok = spec[i + 1:j].upper()
            a, s = SPECIAL[tok]
            out += bytes([a, s])
            i = j + 1
        else:
            ch = spec[i]
            out += bytes([ord(ch) & 0xFF, _scancode(ch)])
            i += 1
    return bytes(out)


def send_keys(spec, then="", timeout=120):
    """Stage KEYS.BIN, have the Compaq pull it and stuff the buffer. `then` is an
    optional program to launch afterward that will consume the keys."""
    (SHARE / "KEYS.BIN").write_bytes(build_keys(spec))
    lines = [
        "@ECHO OFF",
        "ECHO compaq>K.FTP", "ECHO compaq>>K.FTP", "ECHO xfermode passive>>K.FTP",
        "ECHO binary>>K.FTP", "ECHO get KEYS.BIN>>K.FTP", "ECHO quit>>K.FTP",
        f"FTP {MACIP} < K.FTP",
        "KEYIN",
    ]
    if then:
        lines.append(then)
    send("\n".join(lines), timeout=timeout)


if __name__ == "__main__":
    import sys
    print(build_keys(sys.argv[1] if len(sys.argv) > 1 else "DIR{ENTER}").hex())
