#!/usr/bin/env python3
"""Box-audio test suite: end-to-end, against the patched DOSBox.

Checks and prints a scorecard:

  1. header/format  -- client gets a valid BXA1 header matching the conf
                       (rate/bits/channels) and a continuous PCM stream
  2. tone capture   -- a PC-speaker 440 Hz tone is captured non-silent and at
                       the right pitch through resample + 8-bit requantise
                       (proves the master-mix tap carries real audio; SB/OPL
                       ride the same mix)

Exits non-zero if any check fails. Manages the DOSBox process itself.

Usage: run_tests.py [--dosbox PATH]
"""
import argparse
import os
import socket
import struct
import subprocess
import sys
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent       # virtvga/boxaudio/tests
MODULE = HERE.parent                          # virtvga/boxaudio
BUNDLE = MODULE.parent                        # virtvga
DEFAULT_BIN = Path(os.environ.get(
    "BOXAUDIO_DOSBOX",
    BUNDLE / "build/dosbox-staging/build/ninja-release/dosbox"))
TONE_CONF = HERE / "tone.conf"
PORT = 6401
MAGIC = b"BXA1"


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


def capture(binary, seconds, out_path):
    """Connect, parse header, record `seconds` of PCM to a WAV. Returns
    (rate, bits, channels, total_bytes)."""
    proc = launch_dosbox(binary, TONE_CONF, HERE)
    try:
        sock = connect(time.time() + 8.0)
        hdr = recv_exact(sock, 12)
        if hdr[0:4] != MAGIC:
            raise AssertionError("bad magic %r" % hdr[0:4])
        rate = struct.unpack_from("<I", hdr, 4)[0]
        bits, channels = hdr[8], hdr[9]
        wav = wave.open(str(out_path), "wb")
        wav.setnchannels(channels)
        wav.setsampwidth(bits // 8)
        wav.setframerate(rate)
        total = 0
        end = time.time() + seconds
        while time.time() < end:
            chunk = sock.recv(4096)
            if not chunk:
                break
            wav.writeframesraw(chunk)
            total += len(chunk)
        wav.close()
        sock.close()
        return rate, bits, channels, total
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def loudest_window(samples, rate, win_frac=0.1):
    win = int(rate * win_frac)
    best, at = 0, 0
    for i in range(0, len(samples) - win, win):
        p = max(abs(x) for x in samples[i:i + win])
        if p > best:
            best, at = p, i
    return best, at


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dosbox", default=str(DEFAULT_BIN))
    args = ap.parse_args()
    binary = Path(args.dosbox)
    if not binary.exists():
        print("dosbox binary not found: %s -- run ../../build.sh first" % binary)
        return 1

    out = Path("/tmp/boxaudio_test.wav")
    rate, bits, channels, total = capture(binary, 8.0, out)

    results = []

    # 1. header / format / continuity
    ok_fmt = (rate == 11025 and bits == 8 and channels == 1 and total > 11025)
    results.append(("header/format", ok_fmt,
                    "%d Hz %d-bit ch%d, %.1f KB" %
                    (rate, bits, channels, total / 1024.0)))

    # 2. tone capture: non-silent + ~440 Hz
    w = wave.open(str(out)); n = w.getnframes(); d = w.readframes(n)
    s = [b - 128 for b in d]
    peak, at = loudest_window(s, rate)
    seg = s[at:at + rate // 5]
    zc = sum(1 for j in range(1, len(seg)) if (seg[j - 1] < 0) != (seg[j] < 0))
    freq = zc / 2 / 0.2 if seg else 0
    ok_tone = peak > 20 and 380 < freq < 500
    results.append(("tone capture", ok_tone,
                    "peak %d/128, ~%.0f Hz (expect 440)" % (peak, freq)))

    print("\n  box-audio test scorecard")
    print("  " + "-" * 46)
    all_ok = True
    for name, ok, detail in results:
        print("  %-16s %s  %s" % (name, "PASS" if ok else "FAIL", detail))
        all_ok = all_ok and ok
    print()
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
