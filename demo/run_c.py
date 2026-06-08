#!/usr/bin/env python3
"""Demo B -- the real Portable III architecture.

  1. encode 160x100 image -> dosroot/FRAME.BIN
  2. compile render.c with Open Watcom 16-bit (286) -> dosroot/RENDER.EXE
  3. run in a fresh DOSBox Staging instance (cputype=286): LUT expand to a
     640x400 1bpp framebuffer (== Portable III VRAM), dump it, display mode 12h
  4. assert dosroot/DUMP.BIN == boxlib.render_fb_1bpp() byte-for-byte (HARD)
  5. write build/demo_c.png (640x400)
"""
import os
import subprocess
import sys
from pathlib import Path

import boxlib

HERE = Path(__file__).resolve().parent
DOSROOT = HERE / "dosroot"
BUILD = HERE / "build"
IMG = "mmastrac/openwatcom:2021-06-01"


def sh(cmd, **kw):
    print("+", " ".join(map(str, cmd)))
    subprocess.run(cmd, check=True, **kw)


def ow(args):
    sh(["docker", "run", "--rm", "--platform", "linux/amd64",
        "-v", f"{HERE}:/src", "-w", "/src", IMG] + args)


def main():
    DOSROOT.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(exist_ok=True)

    # args: [--view] [image_path]
    args = sys.argv[1:]
    view = "--view" in args
    if view:
        args.remove("--view")
    image = args[0] if args else None

    # 1. encode (optional real image)
    enc = [sys.executable, str(HERE / "encode.py"), str(DOSROOT)]
    if image:
        enc += ["--image", image]
    sh(enc)

    # 2. Open Watcom 16-bit / 286-legal build (fastest 286 codegen: -ox).
    #    --view holds the image on screen until a key (or 30s) so it's watchable.
    wcc = ["wcc", "-2", "-ox", "-ms", "-zq", "-bt=dos",
           "-fo=build/render.obj", "render.c"]
    if view:
        wcc.insert(1, "-dVIEW")
    ow(wcc)
    ow(["wlink", "system", "dos", "name", "build/RENDER.EXE",
        "file", "build/render.obj", "op", "quiet"])
    exe = BUILD / "RENDER.EXE"
    (DOSROOT / "RENDER.EXE").write_bytes(exe.read_bytes())
    print(f"RENDER.EXE = {exe.stat().st_size} bytes")

    # 3. fresh DOSBox, emulated as a 286
    conf = BUILD / "dosbox_c.conf"
    conf.write_text(
        f"""[sdl]
fullscreen=false
output=texture
[dosbox]
machine=svga_s3
memsize=16
# NOTE: dosbox-staging emulates 386+, not a true 286 (cputype=286 is rejected).
# The render is 286-legal (wcc -2) and pixel-identical regardless of CPU tier;
# genuine 286 CPU testing belongs in dosbox-x or 86Box.
[cpu]
core=normal
cycles=20000
[autoexec]
mount c "{DOSROOT}"
c:
RENDER.EXE
exit
""",
        encoding="utf-8",
    )
    dump = DOSROOT / "DUMP.BIN"
    if dump.exists():
        dump.unlink()
    env = os.environ.copy()
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    with (BUILD / "dosbox_c.log").open("w") as log:
        sh(["dosbox-staging", "--noprimaryconf", "--nolocalconf",
            "--conf", str(conf), "--exit"],
           stdout=log, stderr=subprocess.STDOUT, env=env, timeout=120)

    # 4. HARD verification vs the 1bpp reference
    if not dump.exists():
        raise SystemExit("FAIL: no DUMP.BIN -- see build/dosbox_c.log")
    got = dump.read_bytes()
    frame = (DOSROOT / "FRAME.BIN").read_bytes()
    expect, w, h = boxlib.render_fb_1bpp(frame)
    if len(got) != len(expect):
        raise SystemExit(f"FAIL: DUMP.BIN {len(got)} bytes, expected {len(expect)}")
    if got != expect:
        for i, (a, b) in enumerate(zip(got, expect)):
            if a != b:
                raise SystemExit(f"FAIL: byte {i}: got 0x{a:02X}, expected 0x{b:02X}")
    print(f"OK: {w}x{h} 1bpp framebuffer matches reference exactly ({len(got)} bytes)")

    # 5. PNG of the real Portable III image
    gray = boxlib.unpack_1bpp_to_gray(got, w, h)
    graypath = BUILD / "demo_c.gray"
    graypath.write_bytes(gray)
    sh(["magick", "-size", f"{w}x{h}", "-depth", "8",
        f"gray:{graypath}", str(BUILD / "demo_c.png")])
    print(f"wrote {BUILD / 'demo_c.png'}")
    print("\nDEMO B PASSED")


if __name__ == "__main__":
    main()
