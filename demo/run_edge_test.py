#!/usr/bin/env python3
"""Try edge-protected washout / rotoscope vs the baseline.

Produces A/B contact sheets (baseline `stable_video` | `edge_calm` | `roto`) and
measures the **delta cell-change rate** between two consecutive frames — the
sparse-transfer payoff (fewer of the 2000 box cells change -> less on the wire).

  /usr/bin/python3 run_edge_test.py        (numpy + PIL; use /usr/bin/python3)
"""
import os
import sys

import numpy as np

from convert import PROFILES, pack, run
from convert.contact import sheet

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
TITLE = os.path.join(HERE, "doom", "frames", "frame_0100.png")
PLAY = os.path.join(HERE, "doom", "play", "f0090.png")
PLAY2 = os.path.join(HERE, "doom", "play", "f0091.png")

COMPARE = ["stable_video", "edge_calm", "roto"]


def selftest():
    for name in ("edge_calm", "roto"):
        b = run(TITLE, PROFILES[name])
        assert b.shape == (100, 160), f"{name}: shape {b.shape}"
        assert b.dtype == np.uint8 and set(np.unique(b)) <= {0, 1}, f"{name}: values"
        assert len(pack(b)) == 2000, f"{name}: pack size"
    print("SELFTEST OK: edge_calm + roto produce valid 2000-byte frames")


def delta_rate(a_src, b_src, profile):
    """% of the 2000 box cells that change between two frames under `profile`."""
    a = np.frombuffer(pack(run(a_src, PROFILES[profile])), np.uint8)
    b = np.frombuffer(pack(run(b_src, PROFILES[profile])), np.uint8)
    return 100.0 * np.count_nonzero(a != b) / a.size


def main():
    for f in (TITLE, PLAY, PLAY2):
        if not os.path.exists(f):
            sys.exit(f"FAIL: missing source frame {f}")
    selftest()

    items = [(n, PROFILES[n]) for n in COMPARE]
    s1 = sheet(TITLE, items, cols=3, out=os.path.join(BUILD, "sheet_edge_title.png"))
    s2 = sheet(PLAY, items, cols=3, out=os.path.join(BUILD, "sheet_edge_gameplay.png"))
    print("WROTE:\n ", s1, "\n ", s2)

    print("\nDelta cell-change rate (2000 box cells), consecutive gameplay frames:")
    for n in COMPARE:
        print(f"  {n:14s} {delta_rate(PLAY, PLAY2, n):5.1f}%  cells change/frame")
    print("(lower = fewer cells on the wire = sparser transfers)")


if __name__ == "__main__":
    main()
