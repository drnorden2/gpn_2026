#!/usr/bin/env python3
"""Read the Compaq's text screen over the control loop.

Runs SCRDUMP.COM on the Compaq (dumps the B800 text buffer to SCR.BIN), has it
FTP-push SCR.BIN back, then decodes the 80x25 char cells (CP437) to text.
No vision needed -- the screen comes back as characters.

  /usr/bin/python3 screen.py            print the current screen
"""
import sys
import time

from compaq_ctl import SHARE, send

MACIP = "172.20.10.11"
SCR = SHARE / "SCR.BIN"

# @ECHO OFF + CLS so the captured screen is clean; caller can prepend their own.
def _grab(prep):
    return "\n".join([
        "@ECHO OFF",
        *prep,
        "SCRDUMP",
        "ECHO compaq>P.FTP",
        "ECHO compaq>>P.FTP",
        "ECHO xfermode passive>>P.FTP",
        "ECHO binary>>P.FTP",
        "ECHO put SCR.BIN SCR.BIN>>P.FTP",
        "ECHO quit>>P.FTP",
        f"FTP {MACIP} < P.FTP",
    ])


def decode(data):
    if len(data) < 4004:
        raise ValueError(f"SCR.BIN too short: {len(data)} bytes")
    vmode, curcol, currow = data[0], data[1], data[2]
    chars = data[4:4004][0::2]              # even bytes = characters
    text = chars.decode("cp437")
    rows = [text[i * 80:(i + 1) * 80] for i in range(25)]
    return vmode, (curcol, currow), rows


def read_screen(prep=(), timeout=120):
    if SCR.exists():
        SCR.unlink()
    send(_grab(list(prep)), timeout=timeout)   # runs SCRDUMP + pushes SCR.BIN
    for _ in range(60):
        if SCR.exists() and SCR.stat().st_size >= 4004:
            break
        time.sleep(0.25)
    return decode(SCR.read_bytes())


def render(vmode, cur, rows):
    out = [f"+-- Compaq screen  mode={vmode:#04x}  cursor=({cur[0]},{cur[1]}) " + "-" * 22 + "+"]
    for r in rows:
        out.append("|" + r.replace("\x00", " ") + "|")
    out.append("+" + "-" * 80 + "+")
    return "\n".join(out)


if __name__ == "__main__":
    prep = sys.argv[1:] or ["CLS", "VER"]
    print(render(*read_screen(prep=prep)))
