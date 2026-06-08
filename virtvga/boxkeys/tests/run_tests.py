#!/usr/bin/env python3
"""Box-keys test suite: end-to-end, against the patched DOSBox.

Checks and prints a scorecard:

  1. magic/framing  -- client gets the 4-byte 'BXK1' greeting, and the wire
                       encoder produces correct 2-byte make/break frames
                       (pure unit check, no DOSBox needed)
  2. key injection  -- a known string typed over the socket lands in a DOS file
                       (COPY CON RESULT.TXT). Proves keystrokes actually reach
                       the emulated keyboard via the PIC-drained queue, not just
                       that bytes were accepted. FAILS HARD on mismatch -- no
                       WARNING-and-continue.

Exits non-zero if any check fails. Manages the DOSBox process itself.

Usage: run_tests.py [--dosbox PATH]
"""
import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent       # virtvga/boxkeys/tests
MODULE = HERE.parent                          # virtvga/boxkeys
BUNDLE = MODULE.parent                        # virtvga
sys.path.insert(0, str(MODULE))
from keymap import KBD, CHAR_TO_KBD           # noqa: E402

DEFAULT_BIN = Path(os.environ.get(
    "BOXKEYS_DOSBOX",
    BUNDLE / "build/dosbox-staging/build/ninja-release/dosbox"))
CONF = HERE / "typeinto.conf"
PORT = 6402
MAGIC = b"BXK1"
FLAG_PRESSED = 0x01


def launch_dosbox(binary, conf, cwd):
    env = dict(os.environ, SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="dummy")
    return subprocess.Popen(
        [str(binary), "--noprimaryconf", "--nolocalconf", "--conf", str(conf)],
        cwd=str(cwd), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def connect(deadline):
    while True:
        try:
            s = socket.create_connection(("127.0.0.1", PORT), timeout=2)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return s
        except OSError:
            if time.time() > deadline:
                raise
            time.sleep(0.1)


def recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        c = sock.recv(n - len(buf))
        if not c:
            raise ConnectionError("closed early")
        buf += c
    return bytes(buf)


def event(code, pressed):
    return bytes((code & 0xFF, FLAG_PRESSED if pressed else 0))


def tap(sock, kbd_name, hold=0.05):
    """Make then break a key, with a hold so DOS registers it."""
    c = KBD[kbd_name]
    sock.sendall(event(c, True))
    time.sleep(hold)
    sock.sendall(event(c, False))
    time.sleep(hold)


def type_string(sock, text):
    for ch in text:
        name = CHAR_TO_KBD[ch]
        tap(sock, name)


def test_framing():
    """Pure unit check of the 2-byte wire frame (no DOSBox)."""
    # KBD_a make then break.
    a = KBD["KBD_a"]
    assert event(a, True) == bytes((a, 0x01)), "make frame wrong"
    assert event(a, False) == bytes((a, 0x00)), "break frame wrong"
    # Spot-check a couple of enum values that must be stable.
    assert KBD["KBD_NONE"] == 0
    assert KBD["KBD_1"] == 1
    assert KBD["KBD_enter"] > 0 and KBD["KBD_space"] > 0
    assert KBD["KBD_left"] and KBD["KBD_up"] and KBD["KBD_down"] and KBD["KBD_right"]
    return True


def test_injection(binary):
    """Type a known string into COPY CON and read it back from RESULT.TXT."""
    result = HERE / "RESULT.TXT"
    if result.exists():
        result.unlink()

    expected = "hello123"
    proc = launch_dosbox(binary, CONF, HERE)
    try:
        sock = connect(time.time() + 10.0)
        hdr = recv_exact(sock, 4)
        if hdr != MAGIC:
            raise AssertionError("bad magic %r (expected BXK1)" % hdr)

        # Give the batch file a moment to reach the COPY CON prompt.
        time.sleep(2.0)
        type_string(sock, expected)
        # Ctrl-Z then Enter terminates COPY CON and writes the file.
        ctrl = KBD["KBD_leftctrl"]
        sock.sendall(event(ctrl, True))
        time.sleep(0.05)
        tap(sock, "KBD_z")
        sock.sendall(event(ctrl, False))
        time.sleep(0.05)
        tap(sock, "KBD_enter")

        # Wait for DOS to flush RESULT.TXT to the mounted host dir.
        deadline = time.time() + 8.0
        got = None
        while time.time() < deadline:
            if result.exists():
                data = result.read_bytes()
                if data.strip():
                    got = data
                    break
            time.sleep(0.2)
        sock.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    if got is None:
        raise AssertionError("RESULT.TXT never written -- no keys reached DOS")
    text = got.decode("ascii", "replace").strip().lower()
    if expected not in text:
        raise AssertionError("typed %r but DOS recorded %r" % (expected, text))
    return "DOS file = %r" % text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dosbox", default=str(DEFAULT_BIN))
    args = ap.parse_args()
    binary = Path(args.dosbox)
    if not binary.exists():
        print("dosbox binary not found: %s -- run ../../build.sh first" % binary)
        return 1

    results = []
    try:
        test_framing()
        results.append(("magic/framing", True, "BXK1 + 2-byte frames"))
    except AssertionError as e:
        results.append(("magic/framing", False, str(e)))

    try:
        detail = test_injection(binary)
        results.append(("key injection", True, detail))
    except AssertionError as e:
        results.append(("key injection", False, str(e)))

    print("\n  box-keys test scorecard")
    print("  " + "-" * 46)
    all_ok = True
    for name, ok, detail in results:
        print("  %-16s %s  %s" % (name, "PASS" if ok else "FAIL", detail))
        all_ok = all_ok and ok
    print()
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
