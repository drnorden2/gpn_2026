#!/usr/bin/env python3
"""Integration test: the unified host conf -> all three streams, end-to-end.

Launches ONE patched DOSBox with demo/doom-all.conf (video 6400 + audio 6401 +
keys 6402) and proves, headlessly and against the running game, that:

  1. video      -- frames arrive and decode to a 160x100 bitmap with a REALISTIC
                   mix of set/clear pixels (NOT all-zero, NOT all-one).
  2. audio      -- ~1s of PCM is NOT pure silence (peak > 0), using the SAME
                   peak_rms the reference player uses. Fails hard if silent.
  3. keys->game -- send ENTER over 6402 and confirm the video frame CHANGES
                   (menu navigation moves pixels) via a before/after diff.

No soft passes: every check FAILS HARD with a clear error. Manages the DOSBox
process itself and kills it (plus any stray ffplay) on the way out.

Usage: run_tests.py [--dosbox PATH]
"""
import argparse
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent            # boxclient/tests
MODULE = HERE.parent                              # boxclient
BUNDLE = MODULE.parent                            # virtvga
sys.path.insert(0, str(MODULE))
import _common as C  # noqa: E402

DEFAULT_BIN = Path(os.environ.get(
    "BOXSTREAM_DOSBOX",
    BUNDLE / "build/dosbox-staging/build/ninja-release/dosbox"))
DEMO = BUNDLE / "demo"
CONF = DEMO / "doom-all.conf"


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


def connect_when_up(port, what, total=60.0):
    deadline = time.monotonic() + total
    while time.monotonic() < deadline:
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=2.0)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return s
        except OSError:
            time.sleep(0.3)
    raise AssertionError("%s port %d never opened in %.0fs" % (what, port, total))


def grab_video_frame(timeout=20.0):
    """Connect to 6400, read the BXV2 greeting, return the first GRAPHICS frame
    as (raw 2000-byte page, set-pixel count). Skips any TEXT frames (e.g. a
    momentary prompt) to keep the DOOM graphics checks well-defined."""
    s = connect_when_up(6400, "video")
    s.settimeout(timeout)
    try:
        C.read_greeting(s)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            kind, payload = C.read_frame(s)
            if kind == C.KIND_GRAPHICS:
                return payload, sum(C.decode_frame_to_pixels(payload))
        raise AssertionError("no GRAPHICS frame within %.0fs" % timeout)
    finally:
        s.close()


def check_video():
    # Graphics mode arms once DOOM reaches mode 13h; retry until a non-blank
    # frame appears (menu has pixels).
    deadline = time.monotonic() + 60
    best = 0
    while time.monotonic() < deadline:
        _, setcount = grab_video_frame()
        best = max(best, setcount)
        total = C.PIX_W * C.PIX_H
        if 0 < setcount < total:        # realistic mix, not all-0/all-1
            return True, "%d/%d pixels set (realistic mix)" % (setcount, total)
        time.sleep(0.5)
    return False, "video never produced a realistic frame (best=%d set)" % best


def check_audio():
    s = connect_when_up(6401, "audio")
    s.settimeout(15.0)
    try:
        rate, bits, ch = C.parse_audio_header(
            C.recv_exact(s, C.AUDIO_HEADER_LEN))
        want = rate * (bits // 8) * ch          # ~1 second
        buf = bytearray()
        end = time.monotonic() + 6.0
        while len(buf) < want and time.monotonic() < end:
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
        peak, rms = C.peak_rms(bytes(buf), bits)
    finally:
        s.close()
    if not buf:
        return False, "no PCM received"
    if peak == 0.0:
        return (False, "PURE SILENCE (peak=0). Check DOOMSND.CFG + -forceSound "
                "+ [sblaster] in doom-all.conf.")
    return True, "%d bytes, peak %.0f%% rms %.1f%% (not silent)" % (
        len(buf), peak * 100, rms * 100)


def check_keys_change_frame():
    """Send ENTER over 6402; assert the video bitmap changes (menu moves)."""
    before, bc = grab_video_frame()
    ks = connect_when_up(6402, "keys")
    if C.recv_exact(ks, 4) != C.KEYS_MAGIC:
        ks.close()
        return False, "keys server did not greet BXK1"
    code = C.KBD["KBD_enter"]
    # A couple of taps to be sure we move within/through a menu.
    for _ in range(3):
        ks.sendall(bytes((code, C.FLAG_PRESSED)))
        time.sleep(0.08)
        ks.sendall(bytes((code, 0)))
        time.sleep(0.4)
    ks.close()
    time.sleep(0.5)
    after, ac = grab_video_frame()
    diff = sum(1 for a, b in zip(before, after) if a != b)
    if diff == 0:
        return (False, "ENTER caused NO frame change (before=%d after=%d set "
                "pixels) -- keys not reaching DOOM" % (bc, ac))
    return True, "ENTER changed %d frame bytes (before=%d after=%d set px)" % (
        diff, bc, ac)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dosbox", default=str(DEFAULT_BIN))
    args = ap.parse_args()
    binary = Path(args.dosbox)
    if not binary.exists():
        sys.exit("FAIL: dosbox not found at %s -- run ../../build.sh" % binary)
    if not CONF.exists():
        sys.exit("FAIL: missing %s" % CONF)

    proc = launch(binary)
    results = []
    try:
        # Give DOOM a moment to reach its menu (graphics mode).
        time.sleep(3.0)
        results.append(("video non-blank", *check_video()))
        results.append(("audio non-silent", *check_audio()))
        results.append(("keys change frame", *check_keys_change_frame()))
    finally:
        kill(proc)
        subprocess.run(["pkill", "-f", "doom-all.conf"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["pkill", "-f", "ffplay"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print("\n  boxclient integration scorecard")
    print("  " + "-" * 56)
    allok = True
    for name, ok, detail in results:
        allok &= ok
        print("  %-20s %s  %s" % (name, "PASS" if ok else "FAIL", detail))
    print()
    print("RESULT:", "ALL PASS" if allok else "FAILURES PRESENT")
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
