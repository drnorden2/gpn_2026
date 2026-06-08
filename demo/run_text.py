#!/usr/bin/env python3
"""Build & run the text-mode / reprogrammed-font player (double-buffered, 8-dot).

Usage: run_text.py [--view]   (--view loops until a key; default plays once)
"""
import os
import subprocess
import sys
from pathlib import Path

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
    view = "--view" in sys.argv
    if not (DOSROOT / "MOVIE.BIN").exists():
        raise SystemExit("no MOVIE.BIN -- run run_movie.py first")

    wcc = ["wcc", "-2", "-ox", "-ms", "-zq", "-bt=dos",
           "-fo=build/textplay.obj", "textplayer.c"]
    if view:
        wcc.insert(1, "-dVIEW")
    ow(wcc)
    ow(["wlink", "system", "dos", "name", "build/TEXTPLAY.EXE",
        "file", "build/textplay.obj", "op", "quiet"])
    (DOSROOT / "TEXTPLAY.EXE").write_bytes((BUILD / "TEXTPLAY.EXE").read_bytes())

    conf = BUILD / "dosbox_text.conf"
    conf.write_text(
        f"""[sdl]
fullscreen=false
output=texture
[dosbox]
machine=svga_s3
memsize=16
[cpu]
core=normal
cycles=20000
[autoexec]
mount c "{DOSROOT}"
c:
TEXTPLAY.EXE
exit
""",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env.setdefault("SDL_AUDIODRIVER", "dummy")
    timeout = None if view else 180
    try:
        with (BUILD / "dosbox_text.log").open("w") as log:
            sh(["dosbox-staging", "--noprimaryconf", "--nolocalconf",
                "--conf", str(conf), "--exit"],
               stdout=log, stderr=subprocess.STDOUT, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        print("(viewer ran to the time limit)")
    print("done")


if __name__ == "__main__":
    main()
