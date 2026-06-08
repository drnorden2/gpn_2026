#!/usr/bin/env python3
"""Encode the first N frames of a 640x400 frame sequence into a box-pixel movie
plus an mp4 preview.

MOVIE.BIN layout:
  'PXM1' (4) | u16 count (LE) | u16 frame_bytes (LE, =2000) | count*2000 frames

Usage: encode_movie.py <frames_dir> [count] [out_dir]
"""
import struct
import subprocess
import sys
from pathlib import Path

import boxlib

HERE = Path(__file__).resolve().parent


def main():
    src = Path(sys.argv[1])
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    out_dir = Path(sys.argv[3]) if len(sys.argv) > 3 else HERE / "dosroot"
    out_dir.mkdir(parents=True, exist_ok=True)
    build = HERE / "build"
    build.mkdir(exist_ok=True)

    frames = sorted(src.glob("f*.png"))[:count]
    if len(frames) < count:
        raise SystemExit(f"need {count} frames, found {len(frames)} in {src}")

    movie = bytearray(b"PXM1" + struct.pack("<HH", count, boxlib.FRAME_BYTES))
    raw = bytearray()  # concatenated 640x400 gray frames for the preview
    for i, fp in enumerate(frames):
        img = boxlib.load_dithered(str(fp))
        fr = boxlib.pack(img)
        movie += fr
        fb, w, h = boxlib.render_fb_1bpp(fr)
        raw += boxlib.unpack_1bpp_to_gray(fb, w, h)
        if (i + 1) % 20 == 0:
            print(f"  encoded {i + 1}/{count}")

    (out_dir / "MOVIE.BIN").write_bytes(movie)
    print(f"wrote {out_dir / 'MOVIE.BIN'} ({len(movie)} bytes, {count} frames)")

    rawp = build / "preview.raw"
    rawp.write_bytes(raw)
    mp4 = build / "matrix_movie.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "gray",
         "-s", "640x400", "-r", "15", "-i", str(rawp),
         "-pix_fmt", "yuv420p", str(mp4)], check=True)
    rawp.unlink()
    print(f"wrote {mp4}")


if __name__ == "__main__":
    main()
