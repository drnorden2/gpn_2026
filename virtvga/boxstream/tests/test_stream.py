#!/usr/bin/env python3
"""End-to-end streaming test + performance evaluation.

Connects to a running boxstream server (e.g. a patched DOSBox playing DOOM),
captures N frames, and evaluates correctness + performance:

  - every frame is exactly 2000 bytes (a valid box page)
  - content is actually live (frames change over time)
  - effective FPS, inter-frame latency distribution, bandwidth

Exits non-zero on any failed assertion. Saves the last frame as Braille text
for visual evidence.

Usage: test_stream.py [--host H] [--port P] [--frames N]
                      [--connect-timeout S] [--save PATH]
"""
import argparse
import socket
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # for viewer.render + box_proto
import viewer  # noqa: E402
import box_proto as P  # noqa: E402

FRAME_BYTES = 2000


def connect_with_retry(host, port, timeout_s):
    deadline = time.monotonic() + timeout_s
    last_err = None
    while time.monotonic() < deadline:
        try:
            s = socket.create_connection((host, port), timeout=2.0)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            # The connect timeout must not leak into recv: the first frame may
            # be seconds away (the guest hasn't entered a graphics mode yet).
            s.settimeout(30.0)
            return s
        except OSError as e:
            last_err = e
            time.sleep(0.25)
    raise SystemExit(f"FAIL: could not connect to {host}:{port} within "
                     f"{timeout_s}s ({last_err})")


def recv_exactly(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise SystemExit(f"FAIL: stream closed after {len(buf)} bytes")
        buf.extend(chunk)
    return bytes(buf)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=6400)
    ap.add_argument("--frames", type=int, default=120)
    ap.add_argument("--warmup", type=int, default=24,
                    help="frames to skip before measuring steady-state perf "
                         "(the guest's mode switch + slow menu screens)")
    ap.add_argument("--connect-timeout", type=float, default=30.0)
    ap.add_argument("--save", default=str(HERE / "last_frame.txt"))
    args = ap.parse_args()

    print(f"connecting to {args.host}:{args.port} ...")
    sock = connect_with_retry(args.host, args.port, args.connect_timeout)
    P.read_greeting(sock)
    print("connected (BXV2); capturing GRAPHICS frames")

    times = []
    frames = []
    t_first = None
    captured = 0
    while captured < args.frames:
        kind, payload = P.read_frame(sock)
        if kind != "G":
            continue  # this test exercises the DOOM graphics stream
        now = time.monotonic()
        if t_first is None:
            t_first = now
        times.append(now)
        frames.append(payload)
        captured += 1
    sock.close()

    # --- correctness ---
    failures = []
    if any(len(f) != FRAME_BYTES for f in frames):
        failures.append("not all frames were 2000 bytes")

    changed = sum(1 for a, b in zip(frames, frames[1:]) if a != b)
    liveness = changed / max(1, len(frames) - 1)
    unique = len({bytes(f) for f in frames})
    if changed == 0:
        failures.append("content never changed (stream not live / static)")

    nonblank = sum(1 for f in frames if any(f))
    if nonblank == 0:
        failures.append("all frames were blank")

    # --- performance (steady-state: skip warmup) ---
    warm = times[args.warmup:] if len(times) > args.warmup + 2 else times
    span = warm[-1] - warm[0] if len(warm) > 1 else 0.0
    fps = (len(warm) - 1) / span if span > 0 else 0.0
    intervals_ms = [(b - a) * 1000.0 for a, b in zip(warm, warm[1:])]
    intervals_ms.sort()

    def pct(p):
        if not intervals_ms:
            return 0.0
        k = min(len(intervals_ms) - 1, int(p / 100.0 * len(intervals_ms)))
        return intervals_ms[k]

    print("\n=== correctness ===")
    print(f"frames captured     {len(frames)}")
    print(f"all 2000 bytes      {all(len(f) == FRAME_BYTES for f in frames)}")
    print(f"non-blank frames    {nonblank}/{len(frames)}")
    print(f"liveness (changed)  {liveness * 100:.1f}%  ({changed} transitions)")
    print(f"unique frames       {unique}")

    print(f"\n=== performance (steady-state, {len(warm)} frames "
          f"after {args.warmup} warmup) ===")
    print(f"effective FPS       {fps:.1f}")
    print(f"frame interval ms   min {intervals_ms[0]:.1f} / "
          f"median {statistics.median(intervals_ms):.1f} / "
          f"p95 {pct(95):.1f} / max {intervals_ms[-1]:.1f}")
    print(f"bandwidth           {fps * FRAME_BYTES / 1024:.1f} KiB/s "
          f"(raw 2000 B/frame)")

    # --- evidence ---
    last_braille = viewer.render(frames[-1])
    Path(args.save).write_text(last_braille + "\n", encoding="utf-8")
    print(f"\nsaved last frame (Braille) -> {args.save}")

    if failures:
        print("\nFAIL: " + "; ".join(failures))
        return 1
    print("\nPASS: live 2000-byte box-page stream verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
