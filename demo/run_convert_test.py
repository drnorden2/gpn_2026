#!/usr/bin/env python3
"""Test the modular converter: hard self-checks, then A/B contact sheets across
every profile and every dither mode. Run with /usr/bin/python3 (numpy+PIL).

  /usr/bin/python3 run_convert_test.py
"""
import os
import sys

import numpy as np

from convert import DEFAULTS, DITHER_MODES, PROFILES, pack, run
from convert.contact import sheet

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
TITLE = os.path.join(HERE, "doom", "frames", "frame_0100.png")     # DOOM title
PLAY = os.path.join(HERE, "doom", "play", "f0090.png")             # gameplay


def selftest():
    src = TITLE
    for mode in DITHER_MODES:
        b = run(src, {**PROFILES["linear_fs"], "dither": mode,
                      "dither_args": {"dbs_passes": 2}})
        assert b.shape == (100, 160), f"{mode}: shape {b.shape}"
        assert b.dtype == np.uint8 and set(np.unique(b)) <= {0, 1}, f"{mode}: values"
        assert len(pack(b)) == 2000, f"{mode}: pack size"
    # legacy path must still produce a valid frame
    assert len(pack(run(src, PROFILES["legacy_fs"]))) == 2000
    print(f"SELFTEST OK: {len(DITHER_MODES)} dither modes, all pack to 2000 bytes")


def main():
    if not os.path.exists(TITLE) or not os.path.exists(PLAY):
        sys.exit(f"FAIL: need source frames {TITLE} and {PLAY}")
    selftest()

    profile_items = list(PROFILES.items())
    s1 = sheet(TITLE, profile_items, cols=3,
               out=os.path.join(BUILD, "sheet_profiles_title.png"))
    s2 = sheet(PLAY, profile_items, cols=3,
               out=os.path.join(BUILD, "sheet_profiles_gameplay.png"))

    # head-to-head: every dither mode at one fixed good tone
    fixed = {**DEFAULTS, "space": "linear",
             "tone": [{"op": "clahe", "clip": 3.0}], "resample": "lanczos"}
    dmodes = [(m, {**fixed, "dither": m, "dither_args": {"dbs_passes": 6}})
              for m in DITHER_MODES]
    s3 = sheet(TITLE, dmodes, cols=4,
               out=os.path.join(BUILD, "sheet_dithers_title.png"))
    s4 = sheet(PLAY, dmodes, cols=4,
               out=os.path.join(BUILD, "sheet_dithers_gameplay.png"))

    print("WROTE:")
    for p in (s1, s2, s3, s4):
        print(" ", p)


if __name__ == "__main__":
    main()
