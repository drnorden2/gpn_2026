#!/usr/bin/env python3
"""End-to-end evidence for the mode-aware BXV2 pipeline (the three rules).

Launches the patched DOSBox with demo/modecycle.conf (MODECYC visits
TEXT -> GRAPHICS -> TEXT in a loop), connects a probe to :6400, reads the BXV2
greeting, and classifies the typed-frame stream. Asserts, with concrete numbers
and FAIL-HARD on any mismatch:

  1. TEXT-as-real-text     : 'T' frames arrive carrying the exact marker strings
                             MODECYC prints (real chars, not downsampled mush).
  2. GRAPHICS-as-box-pages : 'G' frames arrive with a realistic set/clear box mix
                             (not all-0 / all-1).
  3. transition observed   : the stream shows T -> G -> T kind transitions (the
                             receiver keys its font restore off exactly this).

Saves evidence (a captured TEXT page as real characters + a captured GRAPHICS
page as braille) under tests/evidence_*.txt.

Usage: verify_modeaware.py [--dosbox PATH] [--seconds N]
"""
import argparse
import os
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
import viewer  # noqa: E402

DEFAULT_BIN = Path(os.environ.get(
    "BOXSTREAM_DOSBOX",
    BUNDLE / "build/dosbox-staging/build/ninja-release/dosbox"))
DEMO = BUNDLE / "demo"
CONF = DEMO / "modecycle.conf"
PORT = 6400
MARKER_A = "MARKER_A"
MARKER_B = "MARKER_B"


def launch(binary):
    env = dict(os.environ, SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="dummy")
    return subprocess.Popen(
        [str(binary), "--noprimaryconf", "--nolocalconf", "--conf", str(CONF)],
        cwd=str(DEMO), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)


def kill(proc):
    if proc and proc.poll() is None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def connect_when_up(total=60.0):
    deadline = time.monotonic() + total
    while time.monotonic() < deadline:
        try:
            s = socket.create_connection(("127.0.0.1", PORT), timeout=2.0)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return s
        except OSError:
            time.sleep(0.3)
    raise AssertionError("port %d never opened in %.0fs" % (PORT, total))


def text_chars(payload):
    return bytes(payload[i] for i in range(0, len(payload), 2)).decode("cp437")


def box_setcount(page):
    """Count set sub-pixels across a 2000-byte box page (each byte = 8 boxes)."""
    total = len(page) * 8
    setpx = sum(bin(b).count("1") for b in page)
    return setpx, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dosbox", default=str(DEFAULT_BIN))
    ap.add_argument("--seconds", type=float, default=40.0)
    args = ap.parse_args()
    binary = Path(args.dosbox)
    if not binary.exists():
        sys.exit("FAIL: dosbox not found at %s -- run ../../build.sh" % binary)
    if not CONF.exists():
        sys.exit("FAIL: missing %s" % CONF)

    proc = launch(binary)
    # Track the sequence of distinct kinds and what we proved.
    kinds_seq = []
    text_markers = set()
    saw_marker_a = saw_marker_b = False
    best_text_page = None
    best_gfx_page = None
    gfx_realistic = None  # (set, total)

    try:
        s = connect_when_up()
        s.settimeout(15.0)
        P.read_greeting(s)
        end = time.monotonic() + args.seconds
        last_kind = None
        while time.monotonic() < end:
            try:
                kind, payload = P.read_frame(s)
            except (socket.timeout, ConnectionError) as e:
                print("recv ended:", e)
                break
            if kind != last_kind:
                kinds_seq.append(kind)
                last_kind = kind
            if kind == "T":
                t = text_chars(payload)
                if MARKER_A in t:
                    saw_marker_a = True
                    text_markers.add("A")
                if MARKER_B in t:
                    saw_marker_b = True
                    text_markers.add("B")
                if any(ch not in "\x00 " for ch in t):
                    best_text_page = t
            else:  # G
                sc, total = box_setcount(payload)
                if 0 < sc < total:
                    gfx_realistic = (sc, total)
                    best_gfx_page = payload
        s.close()
    finally:
        kill(proc)
        subprocess.run(["pkill", "-f", "modecycle.conf"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # Collapse consecutive duplicates already done; compute the transition story.
    seq = "".join(kinds_seq)
    saw_t_to_g = "TG" in seq or ("T" in seq and "G" in seq and
                                 seq.index("G") > seq.index("T"))
    saw_g_to_t = "GT" in seq

    # Evidence files.
    if best_text_page:
        (HERE / "evidence_text.txt").write_text(best_text_page + "\n",
                                                encoding="utf-8")
    if best_gfx_page:
        (HERE / "evidence_graphics.txt").write_text(
            viewer.render(best_gfx_page) + "\n", encoding="utf-8")

    results = []
    results.append((
        "1. TEXT carries real chars",
        saw_marker_a and saw_marker_b,
        "markers seen: %s (need A+B)" % (",".join(sorted(text_markers)) or "none")))
    results.append((
        "2. GRAPHICS box pages mix",
        gfx_realistic is not None,
        "%d/%d set px (realistic)" % gfx_realistic if gfx_realistic
        else "no realistic G frame seen"))
    results.append((
        "3. T->G->T transitions",
        saw_t_to_g and saw_g_to_t,
        "kind sequence: %s" % seq))

    print("\n  mode-aware (BXV2) evidence scorecard")
    print("  " + "-" * 58)
    allok = True
    for name, ok, detail in results:
        allok &= ok
        print("  %-30s %s  %s" % (name, "PASS" if ok else "FAIL", detail))
    print()
    if best_text_page:
        print("  captured TEXT line:", repr(best_text_page.split("\n")[0][:40]))
    print("  evidence -> tests/evidence_text.txt, tests/evidence_graphics.txt")
    print("RESULT:", "ALL PASS" if allok else "FAILURES PRESENT")
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
