#!/usr/bin/env python3
"""Box-stream test suite: correctness + performance, end to end.

Runs four checks and prints a scorecard:

  1. encoder parity   -- C++ encoder is byte-identical to boxlib (verify_encode)
  2. encoder bench    -- native FS-dither + pack throughput (bench_encode)
  3. graphics stream  -- launch patched DOSBox + DOOM (mode 13h), capture a live
                         2000-byte page stream, evaluate FPS/latency/liveness
  4. text-mode gating -- at the DOS text prompt the card must send NOTHING

Exits non-zero if any check fails. Manages DOSBox process lifecycle itself.

Usage: run_tests.py [--frames N] [--dosbox PATH]
"""
import argparse
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent            # virtvga/boxstream/tests
MODULE = HERE.parent                              # virtvga/boxstream
BUNDLE = MODULE.parent                            # virtvga
sys.path.insert(0, str(MODULE))
import box_proto as P  # noqa: E402
# Self-contained: build.sh puts the patched binary and the demo here in-bundle.
DEFAULT_BIN = Path(os.environ.get(
    "BOXSTREAM_DOSBOX",
    BUNDLE / "build/dosbox-staging/build/ninja-release/dosbox"))
DOOM_DIR = BUNDLE / "demo"
DOOM_CONF = DOOM_DIR / "boxstream-doom.conf"
TEXT_CONF = HERE / "boxstream-textmode.conf"
PORT = 6400


def launch_dosbox(conf, cwd):
    env = dict(os.environ, SDL_AUDIODRIVER="dummy")
    return subprocess.Popen(
        [str(BIN), "--noprimaryconf", "--nolocalconf", "--conf", str(conf)],
        cwd=str(cwd), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def kill(proc):
    if proc and proc.poll() is None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=5)


def wait_for_port(timeout_s):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=1.0):
                return True
        except OSError:
            time.sleep(0.25)
    return False


# --- checks ---------------------------------------------------------------

def check_parity():
    r = subprocess.run([sys.executable, str(MODULE / "verify_encode.py")],
                       capture_output=True, text=True)
    ok = r.returncode == 0
    return ok, (r.stdout.strip().splitlines() or [r.stderr.strip()])[-1]


def check_bench():
    binp = HERE / "bench"
    c = subprocess.run(
        ["clang++", "-std=c++2b", "-O3", str(MODULE / "box_encode.cpp"),
         str(HERE / "bench_encode.cpp"), "-o", str(binp)],
        capture_output=True, text=True)
    if c.returncode != 0:
        return False, "bench compile failed: " + c.stderr.strip()[:200]
    r = subprocess.run([str(binp), "200000"], capture_output=True, text=True)
    fps = re.search(r"max encode fps\s+(\d+)", r.stdout)
    us = re.search(r"us/frame\s+([\d.]+)", r.stdout)
    fps_v = int(fps.group(1)) if fps else 0
    detail = f"{us.group(1)} us/frame, {fps_v} fps capacity" if us else r.stdout
    return fps_v > 1000, detail


def check_graphics_stream(frames):
    if not DOOM_CONF.exists():
        return False, f"missing {DOOM_CONF}", {}
    proc = launch_dosbox(DOOM_CONF, DOOM_DIR)
    try:
        r = subprocess.run(
            [sys.executable, str(HERE / "test_stream.py"),
             "--frames", str(frames), "--connect-timeout", "45"],
            capture_output=True, text=True, timeout=180)
        print(r.stdout)
        if r.returncode != 0 and r.stderr.strip():
            print("  test_stream stderr:", r.stderr.strip())
        metrics = {}
        for key in ("effective FPS", "liveness (changed)", "unique frames"):
            m = re.search(re.escape(key) + r"\s+([\d.]+)", r.stdout)
            if m:
                metrics[key] = m.group(1)
        m = re.search(r"median ([\d.]+)", r.stdout)
        if m:
            metrics["median latency ms"] = m.group(1)
        summary = (f"{metrics.get('effective FPS', '?')} fps, "
                   f"{metrics.get('liveness (changed)', '?')}% live, "
                   f"{metrics.get('median latency ms', '?')} ms median")
        return r.returncode == 0, summary, metrics
    finally:
        kill(proc)


def check_text_capture():
    """BXV2 contract (inverted from the old 'gating' rule): at the text prompt
    the card now STREAMS the real 80x25 char+attr screen as 'T' frames. Assert a
    TEXT frame arrives and carries the known marker string printed by the conf --
    i.e. the real characters, NOT downsampled mush, NOT graphics."""
    proc = launch_dosbox(TEXT_CONF, HERE)
    try:
        if not wait_for_port(45):
            return False, "server never opened the port in text mode"
        s = socket.create_connection(("127.0.0.1", PORT), timeout=2.0)
        s.settimeout(10.0)
        try:
            P.read_greeting(s)
            marker = "BOXSTREAM_TEXT_MARKER_42"
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline:
                kind, payload = P.read_frame(s)
                if kind != "T":
                    return False, f"expected a TEXT frame, got kind {kind!r}"
                # Decode char cells (skip attr) and look for the marker.
                chars = bytes(payload[i] for i in range(0, len(payload), 2))
                text = chars.decode("cp437")
                if marker in text:
                    return True, f"TEXT frame carries '{marker}' (real chars)"
            return False, f"'{marker}' not found in any TEXT frame within 8s"
        finally:
            s.close()
    finally:
        kill(proc)


def main():
    global BIN
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--dosbox", default=str(DEFAULT_BIN))
    args = ap.parse_args()
    BIN = Path(args.dosbox)
    if not BIN.exists():
        sys.exit(f"FAIL: dosbox binary not found at {BIN}")

    results = []

    print("\n##### 1. encoder parity #####")
    ok, d = check_parity(); results.append(("encoder parity", ok, d))

    print("\n##### 2. encoder benchmark #####")
    ok, d = check_bench(); results.append(("encoder benchmark", ok, d))

    print("\n##### 3. graphics-mode live stream (DOOM) #####")
    ok, d, _ = check_graphics_stream(args.frames)
    results.append(("graphics stream", ok, d))

    print("\n##### 4. text-mode capture (real chars) #####")
    ok, d = check_text_capture(); results.append(("text-mode capture", ok, d))

    print("\n" + "=" * 64)
    print("BOXSTREAM TEST SUITE SCORECARD")
    print("=" * 64)
    allok = True
    for name, ok, detail in results:
        allok &= ok
        print(f"  [{'PASS' if ok else 'FAIL'}]  {name:<20} {detail}")
    print("=" * 64)
    print("RESULT:", "ALL PASS" if allok else "FAILURES PRESENT")
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
