#!/usr/bin/env python3
"""Benchmark the text-mode / reprogrammed-font player on an emulated 286
(dosbox-x, cputype=286) and compare to the graphics-mode render cost.

  BENCH_CYCLES env var overrides the cycles estimate (default 2000 ~ 286-12).
"""
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOSROOT = HERE / "dosroot"
BUILD = HERE / "build"
IMG = "mmastrac/openwatcom:2021-06-01"
CYCLES = os.environ.get("BENCH_CYCLES", "2000")


def sh(cmd, **kw):
    print("+", " ".join(map(str, cmd)))
    subprocess.run(cmd, check=True, **kw)


def ow(args):
    sh(["docker", "run", "--rm", "--platform", "linux/amd64",
        "-v", f"{HERE}:/src", "-w", "/src", IMG] + args)


def main():
    if not (DOSROOT / "MOVIE.BIN").exists():
        raise SystemExit("no MOVIE.BIN -- run run_movie.py first")

    ow(["wcc", "-dBENCH", "-2", "-ox", "-ms", "-zq", "-bt=dos",
        "-fo=build/textben.obj", "textplayer.c"])
    ow(["wlink", "system", "dos", "name", "build/TEXTBEN.EXE",
        "file", "build/textben.obj", "op", "quiet"])
    (DOSROOT / "TEXTBEN.EXE").write_bytes((BUILD / "TEXTBEN.EXE").read_bytes())

    conf = BUILD / "dosboxx_text.conf"
    conf.write_text(
        f"""[sdl]
autolock=false
[dosbox]
machine=svga_s3
memsize=16
[cpu]
core=normal
cputype=286
cycles=fixed {CYCLES}
[autoexec]
mount c "{DOSROOT}"
c:
TEXTBEN.EXE
exit
""",
        encoding="utf-8",
    )

    res = DOSROOT / "RESULT.TXT"
    if res.exists():
        res.unlink()
    env = os.environ.copy()
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    with (BUILD / "dosboxx_text.log").open("w") as log:
        sh(["dosbox-x", "-conf", str(conf), "-fastlaunch", "-nogui", "-nomenu", "-exit"],
           stdout=log, stderr=subprocess.STDOUT, env=env, timeout=120)

    if not res.exists():
        raise SystemExit("FAIL: no RESULT.TXT -- see build/dosboxx_text.log")
    d = dict(kv.split("=") for kv in res.read_text(encoding="cp437").strip().split())
    frames, ticks = int(d["frames"]), int(d["ticks"])
    secs = ticks / 18.2065
    fps = frames / secs if secs else 0.0
    print(f"\n=== TEXT-MODE / font player (dosbox-x cputype=286, cycles=fixed {CYCLES}) ===")
    print(f"  {frames} frames in {ticks} ticks ({secs:.2f}s)  ->  {fps:.1f} fps")
    print("  per frame = 2000 char-byte writes (font expands to pixels in hardware)")
    print("  compare: graphics-mode software expand was ~6 fps (32000 writes/frame)")


if __name__ == "__main__":
    main()
