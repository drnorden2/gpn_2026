#!/usr/bin/env python3
"""End-to-end demo harness.

  1. encode a 160x100 image -> dosroot/FRAME.BIN
  2. assemble render.asm -> dosroot/RENDER.COM  (NASM, fastest inner loop)
  3. run it in a fresh DOSBox Staging instance (mode 13h render + framebuffer dump)
  4. assert dosroot/DUMP.BIN == the independently computed framebuffer (HARD)
  5. write build/demo_out.png

Fails hard on any mismatch -- a green run means the DOS program really produced
the exact pixels the spec demands.
"""
import os
import subprocess
import sys
from pathlib import Path

import boxlib

HERE = Path(__file__).resolve().parent
DOSROOT = HERE / "dosroot"
BUILD = HERE / "build"


def sh(cmd, **kw):
    print("+", " ".join(map(str, cmd)))
    subprocess.run(cmd, check=True, **kw)


def main():
    DOSROOT.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)

    # 1. encode
    sh([sys.executable, str(HERE / "encode.py"), str(DOSROOT)])

    # 2. assemble
    com = DOSROOT / "RENDER.COM"
    sh(["nasm", "-f", "bin", str(HERE / "render.asm"), "-o", str(com)])
    print(f"RENDER.COM = {com.stat().st_size} bytes")

    # 3. fresh DOSBox Staging instance
    conf = BUILD / "dosbox.conf"
    conf.write_text(
        f"""[sdl]
fullscreen=false
output=texture
[dosbox]
machine=svga_s3
memsize=16
[cpu]
core=normal
cputype=386
cycles=20000
[autoexec]
mount c "{DOSROOT}"
c:
RENDER.COM
exit
""",
        encoding="utf-8",
    )

    dump = DOSROOT / "DUMP.BIN"
    if dump.exists():
        dump.unlink()
    env = os.environ.copy()
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    with (BUILD / "dosbox.log").open("w") as log:
        sh(["dosbox-staging", "--noprimaryconf", "--nolocalconf",
            "--conf", str(conf), "--exit"],
           stdout=log, stderr=subprocess.STDOUT, env=env, timeout=120)

    # 4. HARD verification: byte-exact framebuffer compare
    if not dump.exists():
        raise SystemExit("FAIL: DOSBox produced no DUMP.BIN -- see build/dosbox.log")
    got = dump.read_bytes()
    frame = (DOSROOT / "FRAME.BIN").read_bytes()
    expect, fbw, fbh = boxlib.render_fb(frame, box=2)
    if len(got) != len(expect):
        raise SystemExit(f"FAIL: DUMP.BIN is {len(got)} bytes, expected {len(expect)}")
    if got != expect:
        for i, (a, b) in enumerate(zip(got, expect)):
            if a != b:
                raise SystemExit(
                    f"FAIL: framebuffer mismatch at byte {i} "
                    f"(pixel {i % fbw},{i // fbw}): got {a}, expected {b}")
    print(f"OK: {fbw}x{fbh} framebuffer matches reference exactly ({len(got)} bytes)")

    # 5. PNG of what the screen showed
    out_png = BUILD / "demo_out.png"
    sh(["magick", "-size", f"{fbw}x{fbh}", "-depth", "8", f"gray:{dump}", str(out_png)])
    print(f"wrote {out_png}")
    print("\nDEMO PASSED")


if __name__ == "__main__":
    main()
