#!/usr/bin/env python3
"""Capture live shaded frames from the DOSBox boxstream TCP port.

Starts DOSBox with doom-shaded.conf (headless), subscribes to TCP port 6400,
reads BXV2-framed 'S' (shaded 4000-byte char+attr) frames, saves them to
a PXM1 .CAP file ready for render_composite.py --cap.

  /usr/bin/python3 showcase/capture_stream.py [--seconds 15] [--out showcase/build/doom_live.cap]
"""
import argparse
import os
import socket
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEMO_DIR = os.path.join(ROOT, "virtvga", "demo")
DOSBOX   = os.path.join(ROOT, "virtvga", "build", "dosbox-staging", "build",
                        "ninja-release", "dosbox")
CONF     = os.path.join(DEMO_DIR, "doom-shaded.conf")

TCP_PORT  = 6400
FRAME_LEN = 4000   # 80*25*2 bytes, char+attr interleaved


def read_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("stream closed")
        buf += chunk
    return buf


def capture(seconds, out_path):
    env = os.environ.copy()
    env["SDL_VIDEODRIVER"]  = "dummy"
    env["SDL_AUDIODRIVER"]  = "dummy"

    print(f"starting DOSBox: {DOSBOX}")
    proc = subprocess.Popen(
        [DOSBOX, "--conf", CONF],
        cwd=DEMO_DIR,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Wait for the stream port to open
    sock = None
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            sock = socket.create_connection(("127.0.0.1", TCP_PORT), timeout=1)
            break
        except (ConnectionRefusedError, OSError):
            time.sleep(0.25)
    if sock is None:
        proc.terminate()
        raise RuntimeError(f"could not connect to port {TCP_PORT} after 20 s")

    print(f"connected to TCP {TCP_PORT} — capturing {seconds} s ...")
    sock.settimeout(5.0)

    # Server greets with 4-byte "BXV2" magic before any frames
    greeting = read_exact(sock, 4)
    if greeting != b"BXV2":
        proc.terminate()
        raise RuntimeError(f"unexpected greeting: {greeting!r}")

    frames = []
    deadline = time.time() + seconds
    try:
        while time.time() < deadline:
            # BXV2 frame header: [type u8][kind u8][len u16-LE]
            hdr = read_exact(sock, 4)
            ftype, kind, lo, hi = hdr
            length = lo | (hi << 8)
            payload = read_exact(sock, length)
            if chr(kind) == "S" and length == FRAME_LEN:
                frames.append(payload)
                if len(frames) % 30 == 0:
                    print(f"  {len(frames)} frames captured …")
    except (EOFError, socket.timeout, OSError):
        pass
    finally:
        sock.close()
        proc.terminate()
        proc.wait(timeout=5)

    if not frames:
        raise RuntimeError("no 'S' frames received — check DOSBox log")

    # Write PXM1 .CAP
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    count = len(frames)
    with open(out_path, "wb") as f:
        f.write(b"PXM1")
        f.write(struct.pack("<HH", count, FRAME_LEN))
        for pg in frames:
            f.write(pg)
    print(f"wrote {out_path}  ({count} frames, {os.path.getsize(out_path)//1024} KB)")
    return out_path


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=int, default=15)
    ap.add_argument("--out", default=os.path.join(HERE, "build", "doom_live.cap"))
    args = ap.parse_args()
    capture(args.seconds, args.out)


if __name__ == "__main__":
    main()
