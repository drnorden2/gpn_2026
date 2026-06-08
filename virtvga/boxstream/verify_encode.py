#!/usr/bin/env python3
"""Prove the C++ box encoder is byte-for-byte identical to boxlib.

Feeds the SAME 160x100 grayscale (produced by boxlib._load_gray, i.e. the exact
bytes ImageMagick yields) into both pipelines:

  golden = boxlib.load_dithered(img) -> boxlib.pack            (Python reference)
  got    = FloydSteinbergDither(gray) -> PackBoxes             (C++ production)

A real image is synthesised with ImageMagick so the dither has gradients to
diffuse across. Fails hard on any mismatch -- no soft pass.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOXLIB_DIR = HERE.parent.parent / "demo"
sys.path.insert(0, str(BOXLIB_DIR))

import boxlib  # noqa: E402


def build_cpp(workdir: Path) -> Path:
    bin_path = workdir / "verify"
    subprocess.run(
        ["clang++", "-std=c++17", "-O2",
         str(HERE / "box_encode.cpp"), str(HERE / "box_encode_verify.cpp"),
         "-o", str(bin_path)],
        check=True,
    )
    return bin_path


def make_test_image(path: Path) -> None:
    # A radial gradient + plasma gives smooth ramps (exercise error diffusion)
    # plus hard edges (exercise the threshold). Deterministic via -seed.
    subprocess.run(
        ["magick", "-size", "640x400", "radial-gradient:white-black",
         "(", "-size", "640x400", "plasma:fractal", "-seed", "42", ")",
         "-compose", "Multiply", "-composite", str(path)],
        check=True,
    )


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        img = work / "src.png"
        make_test_image(img)

        # Golden: full boxlib pipeline (magick gray-resize + FS + pack).
        golden = boxlib.pack(boxlib.load_dithered(str(img)))

        # Identical gray input for the C++ side: the exact 160x100 bytes
        # boxlib's FS consumes (boxlib._load_gray == magick gray-resize).
        gray = boxlib._load_gray(str(img))
        assert len(gray) == boxlib.W * boxlib.H, len(gray)
        gray_bin = work / "gray.bin"
        gray_bin.write_bytes(gray)

        verify_bin = build_cpp(work)
        frame_bin = work / "frame.bin"
        subprocess.run([str(verify_bin), str(gray_bin), str(frame_bin)], check=True)
        got = frame_bin.read_bytes()

    if len(got) != len(golden):
        sys.exit(f"FAIL: C++ produced {len(got)} bytes, boxlib {len(golden)}")
    for i, (a, b) in enumerate(zip(got, golden)):
        if a != b:
            cy, cx = divmod(i, boxlib.COLS)
            sys.exit(f"FAIL: byte {i} (cell {cx},{cy}): C++ 0x{a:02X} "
                     f"!= boxlib 0x{b:02X}")
    print(f"OK: C++ encoder byte-for-byte identical to boxlib "
          f"({len(got)}/{len(golden)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
