#!/usr/bin/env python3
"""Benchmark the player on an emulated 286 (dosbox-x, cputype=286).

Builds player.c with -dBENCH, runs it under dosbox-x set to a 286 at an
approximate Portable III clock, reads RESULT.TXT and reports fps.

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

    # build benchmark variant
    ow(["wcc", "-dBENCH", "-2", "-ox", "-ms", "-zq", "-bt=dos",
        "-fo=build/playben.obj", "player.c"])
    ow(["wlink", "system", "dos", "name", "build/PLAYBEN.EXE",
        "file", "build/playben.obj", "op", "quiet"])
    (DOSROOT / "PLAYBEN.EXE").write_bytes((BUILD / "PLAYBEN.EXE").read_bytes())

    conf = BUILD / "dosboxx_bench.conf"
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
PLAYBEN.EXE
exit
""",
        encoding="utf-8",
    )

    res = DOSROOT / "RESULT.TXT"
    if res.exists():
        res.unlink()
    env = os.environ.copy()
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    with (BUILD / "dosboxx_bench.log").open("w") as log:
        sh(["dosbox-x", "-conf", str(conf), "-fastlaunch", "-nogui", "-nomenu", "-exit"],
           stdout=log, stderr=subprocess.STDOUT, env=env, timeout=120)

    if not res.exists():
        raise SystemExit("FAIL: no RESULT.TXT -- see build/dosboxx_bench.log")
    txt = res.read_text(encoding="cp437").strip()
    d = dict(kv.split("=") for kv in txt.split())
    frames, ticks = int(d["frames"]), int(d["ticks"])
    secs = ticks / 18.2065
    fps = frames / secs if secs else 0.0
    print(f"\n=== 286 benchmark (dosbox-x cputype=286, cycles=fixed {CYCLES}) ===")
    print(f"  {frames} frames in {ticks} ticks ({secs:.2f}s)  ->  {fps:.1f} fps")
    print("  (cycles is an estimate of a 12 MHz 286; use 86Box / real hardware")
    print("   for ground truth. Old player was hard-capped at 15 fps.)")


if __name__ == "__main__":
    main()
