#!/usr/bin/env python3
"""Host-side encoder: 160x100 monochrome image -> FRAME.BIN (2000 bytes).

Also emits build/source.png (the source, scaled up) for visual comparison.
Usage: encode.py [out_dir] [--image PATH]
  --image PATH  dither a real image (HEIC/PNG/JPG...) instead of the test pattern
"""
import subprocess
import sys
from pathlib import Path

import boxlib

HERE = Path(__file__).resolve().parent


def main():
    args = sys.argv[1:]
    image = None
    if "--image" in args:
        i = args.index("--image")
        image = args[i + 1]
        del args[i:i + 2]
    out_dir = Path(args[0]) if args else HERE / "dosroot"
    out_dir.mkdir(parents=True, exist_ok=True)
    build = HERE / "build"
    build.mkdir(exist_ok=True)

    img = boxlib.load_dithered(image) if image else boxlib.gen_image()
    frame = boxlib.pack(img)
    (out_dir / "FRAME.BIN").write_bytes(frame)

    # reference PNG of the source (scaled x4 -> 640x400)
    raw = bytearray(boxlib.W * boxlib.H)
    for y in range(boxlib.H):
        row = img[y]
        for x in range(boxlib.W):
            raw[y * boxlib.W + x] = 255 if row[x] else 0
    gray = build / "source_160x100.gray"
    gray.write_bytes(raw)
    subprocess.run(
        ["magick", "-size", f"{boxlib.W}x{boxlib.H}", "-depth", "8",
         f"gray:{gray}", "-scale", "400%", str(build / "source.png")],
        check=True,
    )
    print(f"wrote {out_dir / 'FRAME.BIN'} ({len(frame)} bytes) + {build / 'source.png'}")


if __name__ == "__main__":
    main()
