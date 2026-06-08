#!/usr/bin/env python3
"""Encode the full Matrix clip into a box-pixel movie, build the DOS player, run
it in DOSBox, and verify frame 0 byte-exact. Preview: build/matrix_movie.mp4

Usage: run_movie.py [--view] [count]
  --view   loop the movie until a key (default: play one pass, then exit)
  count    number of frames (default: all frames in the source dir)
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
SRC = Path(os.environ.get("MOVIE_SRC", str(HERE / "source_frames")))


def sh(cmd, **kw):
    print("+", " ".join(map(str, cmd)))
    subprocess.run(cmd, check=True, **kw)


def ow(args):
    sh(["docker", "run", "--rm", "--platform", "linux/amd64",
        "-v", f"{HERE}:/src", "-w", "/src", IMG] + args)


def main():
    args = sys.argv[1:]
    view = "--view" in args
    if view:
        args.remove("--view")
    reuse = "--reuse" in args
    if reuse:
        args.remove("--reuse")
    count = int(args[0]) if args else len(sorted(SRC.glob("f*.png")))  # default: all

    DOSROOT.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(exist_ok=True)

    # 1. encode the movie + mp4 preview (skip with --reuse if MOVIE.BIN exists)
    movie_path = DOSROOT / "MOVIE.BIN"
    if reuse and movie_path.exists():
        count = (movie_path.read_bytes()[4]) | (movie_path.read_bytes()[5] << 8)
        print(f"reusing {movie_path} ({count} frames)")
    else:
        sh([sys.executable, str(HERE / "encode_movie.py"), str(SRC), str(count), str(DOSROOT)])

    # 2. build the player (Open Watcom 16-bit / 286-legal)
    wcc = ["wcc", "-2", "-ox", "-ms", "-zq", "-bt=dos",
           "-fo=build/player.obj", "player.c"]
    if view:
        wcc.insert(1, "-dVIEW")
    ow(wcc)
    ow(["wlink", "system", "dos", "name", "build/PLAYER.EXE",
        "file", "build/player.obj", "op", "quiet"])
    (DOSROOT / "PLAYER.EXE").write_bytes((BUILD / "PLAYER.EXE").read_bytes())
    print(f"PLAYER.EXE = {(BUILD / 'PLAYER.EXE').stat().st_size} bytes")

    # 3. fresh DOSBox
    conf = BUILD / "dosbox_movie.conf"
    conf.write_text(
        f"""[sdl]
fullscreen=false
output=texture
[dosbox]
machine=svga_s3
memsize=16
[cpu]
core=normal
cycles=max
[autoexec]
mount c "{DOSROOT}"
c:
PLAYER.EXE
exit
""",
        encoding="utf-8",
    )
    dump = DOSROOT / "DUMP.BIN"
    if dump.exists():
        dump.unlink()
    env = os.environ.copy()
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    # In --view the player loops until a key, so don't impose a timeout.
    db_timeout = None if view else 300
    with (BUILD / "dosbox_movie.log").open("w") as log:
        try:
            sh(["dosbox-staging", "--noprimaryconf", "--nolocalconf",
                "--conf", str(conf), "--exit"],
               stdout=log, stderr=subprocess.STDOUT, env=env, timeout=db_timeout)
        except subprocess.TimeoutExpired:
            print("(viewer ran to the time limit; stopped)")

    # 4. HARD verify: player's frame-0 framebuffer == reference
    if not dump.exists():
        raise SystemExit("FAIL: no DUMP.BIN -- see build/dosbox_movie.log")
    movie = (DOSROOT / "MOVIE.BIN").read_bytes()
    frame0 = movie[8:8 + boxlib.FRAME_BYTES]
    expect, w, h = boxlib.render_fb_1bpp(frame0)
    got = dump.read_bytes()
    if len(got) != len(expect):
        raise SystemExit(f"FAIL: DUMP.BIN {len(got)} bytes, expected {len(expect)}")
    if got != expect:
        for k, (a, b) in enumerate(zip(got, expect)):
            if a != b:
                raise SystemExit(f"FAIL: frame0 byte {k}: 0x{a:02X} != 0x{b:02X}")
    print(f"OK: player frame-0 framebuffer byte-exact ({len(got)} bytes), {w}x{h}")

    size = len(movie)
    print(f"\nMOVIE: {DOSROOT / 'MOVIE.BIN'}  "
          f"({count} frames x {boxlib.FRAME_BYTES} B = {size} B, {size / 1024:.0f} KB)")
    print(f"PREVIEW: {BUILD / 'matrix_movie.mp4'}")
    print("MOVIE DEMO PASSED")


if __name__ == "__main__":
    main()
