#!/usr/bin/env /usr/bin/python3
"""Re-encode a shaded PXM1 movie into half-font + inversion format.

Input (.SHD):  char = box pattern 0..255, attr = shade level {0x00, 0x0F, 0x07}
Output (.CAP): char = 128 + min(p, 255-p)  (always codes 128..255)
               attr = shade level  (p<128)  OR  inverted shade level (p>=128)
               Caption rows: char = ASCII 0..127, attr = 0x07

Shade-level inversion (p >= 128):
  0x07 full fg  ->  0x70  black fg, full amber bg
  0x0F dim  fg  ->  0x70  (full bg — dim bg unverified; swap to 0xF0 once confirmed)
  0x00 off      ->  0x00  (fully dark, inversion makes no difference)

Usage:
  ./encode_halfshade.py INPUT.SHD CAPTIONS OUTPUT.CAP
"""
import struct
import sys
import numpy as np
from caption import track

ROWS, COLS = 25, 80
CELLS = ROWS * COLS
FBYTES = CELLS * 2

# attr remapping for p < 128 (normal fg cells): remap dim from 0x0F to 0x08
# so that DOSBox colour 8 (reliably remappable) carries the dim amber level.
# On plasma in 23C6h=4 mode: fg nibble 0x08 = 1000 -> bit 3 set -> half-intensity ✓
NORM_ATTR = {0x07: 0x07, 0x0F: 0x08, 0x00: 0x00}

# attr remapping for p >= 128 (inverted bg cells)
# full  0x07 -> 0x70  (bg=7 = full amber)
# dim   0x0F -> 0x80  (bg=8 = dim amber; bit7=bg-intensity if blink disabled)
# off   0x00 -> 0x00  (all black regardless)
INV_ATTR  = {0x07: 0x70, 0x0F: 0x80, 0x00: 0x00}


def transform_frame(raw, cues, frame_idx):
    cells = np.frombuffer(raw, np.uint8).reshape(ROWS, COLS, 2).copy()
    p  = cells[:, :, 0].astype(np.int32)
    at = cells[:, :, 1].copy()

    canon    = np.minimum(p, 255 - p)
    inv_mask = p >= 128

    new_char = (128 + canon).astype(np.uint8)
    new_attr = at.copy()
    for orig, new in NORM_ATTR.items():
        mask = (~inv_mask) & (at == orig)
        new_attr[mask] = new
    for orig, new in INV_ATTR.items():
        mask = inv_mask & (at == orig)
        new_attr[mask] = new

    # overlay real ROM-font captions (returns new arrays, inputs untouched)
    new_char, new_attr = track.overlay(new_char, new_attr, cues, frame_idx)

    out = np.stack([new_char, new_attr], axis=2)
    return out.tobytes()


def main():
    if len(sys.argv) != 4:
        sys.exit("usage: encode_halfshade.py INPUT.SHD CAPTIONS OUTPUT.CAP")
    src, capfile, dst = sys.argv[1], sys.argv[2], sys.argv[3]

    cues = track.parse(capfile)
    print(f"captions: {len(cues)} cues")

    with open(src, "rb") as f:
        hdr = f.read(8)
        if hdr[:4] != b"PXM1":
            sys.exit("not a PXM1 file")
        count  = struct.unpack_from("<H", hdr, 4)[0]
        fbytes = struct.unpack_from("<H", hdr, 6)[0]
        if fbytes != FBYTES:
            sys.exit(f"expected {FBYTES}-byte frames, got {fbytes}")
        frames = [f.read(fbytes) for _ in range(count)]

    print(f"input:  {count} frames x {fbytes} B  ->  transforming...")
    out_frames = []
    for i, fr in enumerate(frames):
        out_frames.append(transform_frame(fr, cues, i))
        if i % 60 == 59 or i == count - 1:
            print(f"\r  {i+1}/{count}", end="", flush=True)
    print()

    with open(dst, "wb") as f:
        f.write(b"PXM1" + struct.pack("<HH", count, FBYTES))
        for fr in out_frames:
            f.write(fr)
    size = count * FBYTES // 1024
    print(f"wrote:  {dst}  ({count} x {FBYTES} B = {size} KB)")


if __name__ == "__main__":
    main()
