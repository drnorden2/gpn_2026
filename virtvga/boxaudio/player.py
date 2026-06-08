#!/usr/bin/env python3
"""Zero-dep reference client for the boxaudio TCP stream.

Connects to a boxaudio server (the patched DOSBox), parses the 12-byte BXA1
header, then records the raw PCM to a WAV file while showing a live VU meter.
The wire format is WAV-native (8-bit unsigned / 16-bit signed LE), so wire
bytes are written straight into the WAV with no conversion.

  python3 player.py [host] [--port N] [--seconds N] [--out FILE] [--play]

--play uses macOS `afplay` on the recorded file when capture finishes.
Stop early with Ctrl-C; the WAV is finalised either way.
"""
import argparse
import socket
import struct
import sys
import time
import wave

MAGIC = b"BXA1"
HEADER_LEN = 12


def recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("stream closed before %d bytes" % n)
        buf += chunk
    return bytes(buf)


def parse_header(raw):
    magic = raw[0:4]
    if magic != MAGIC:
        raise ValueError("bad magic %r (expected %r)" % (magic, MAGIC))
    rate = struct.unpack_from("<I", raw, 4)[0]
    bits = raw[8]
    channels = raw[9]
    if bits not in (8, 16) or channels not in (1, 2):
        raise ValueError("bad format: bits=%d channels=%d" % (bits, channels))
    return rate, bits, channels


def peak_rms(chunk, bits):
    """Return (peak, rms) normalised to 0..1 for a PCM chunk."""
    if not chunk:
        return 0.0, 0.0
    if bits == 8:  # unsigned, centre 128
        samples = [b - 128 for b in chunk]
        full = 128.0
    else:  # 16-bit signed LE
        n = len(chunk) // 2
        samples = struct.unpack("<%dh" % n, chunk[: n * 2])
        full = 32768.0
    if not samples:
        return 0.0, 0.0
    peak = max(abs(s) for s in samples) / full
    rms = (sum(s * s for s in samples) / len(samples)) ** 0.5 / full
    return peak, rms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("host", nargs="?", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=6401)
    ap.add_argument("--seconds", type=float, default=0.0,
                    help="stop after N seconds (0 = until Ctrl-C)")
    ap.add_argument("--out", default="boxaudio_capture.wav")
    ap.add_argument("--play", action="store_true",
                    help="afplay the capture when done (macOS)")
    ap.add_argument("--live", action="store_true",
                    help="play the stream LIVE through ffplay as it arrives")
    args = ap.parse_args()

    deadline = time.time() + 5.0
    while True:
        try:
            sock = socket.create_connection((args.host, args.port), timeout=2)
            break
        except (ConnectionRefusedError, OSError):
            if time.time() > deadline:
                raise
            time.sleep(0.1)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    rate, bits, channels = parse_header(recv_exact(sock, HEADER_LEN))
    print("boxaudio: %d Hz, %d-bit, %s" %
          (rate, bits, "stereo" if channels == 2 else "mono"))

    import subprocess
    ff = None
    wav = None
    if args.live:
        # True live playback: forward PCM to ffplay as it arrives (no
        # record-then-play). ffplay reads raw PCM matching the header format.
        fmt = "u8" if bits == 8 else "s16le"
        layout = "stereo" if channels == 2 else "mono"
        ff = subprocess.Popen(
            ["ffplay", "-hide_banner", "-loglevel", "error", "-nodisp",
             "-autoexit", "-f", fmt, "-ar", str(rate), "-ch_layout", layout,
             "-i", "-"], stdin=subprocess.PIPE)
        sink = ff.stdin
        print("live playback via ffplay (Ctrl-C to stop)")
    else:
        wav = wave.open(args.out, "wb")
        wav.setnchannels(channels)
        wav.setsampwidth(bits // 8)
        wav.setframerate(rate)
        sink = None

    total = 0
    overall_peak = 0.0
    start = time.time()
    try:
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                print("\nstream closed by server")
                break
            if ff is not None:
                sink.write(chunk)
            else:
                wav.writeframesraw(chunk)
            total += len(chunk)
            peak = peak_rms(chunk, bits)[0]
            overall_peak = max(overall_peak, peak)
            bars = int(peak * 40)
            elapsed = time.time() - start
            sys.stdout.write(
                "\r%5.1fs  %6.1f KB  peak[%-40s] %4.0f%%" %
                (elapsed, total / 1024.0, "#" * bars, peak * 100))
            sys.stdout.flush()
            if args.seconds and elapsed >= args.seconds:
                print("\nreached %.1fs" % args.seconds)
                break
    except KeyboardInterrupt:
        print("\ninterrupted")
    finally:
        if ff is not None:
            try:
                ff.stdin.close()
            except OSError:
                pass
            ff.wait()
        if wav is not None:
            wav.close()
        sock.close()

    if args.live:
        print("played %.1f s of live audio (overall peak %.0f%%)" %
              (total / float(rate * (bits // 8) * channels), overall_peak * 100))
        if overall_peak == 0.0:
            print("WARNING: stream was pure silence", file=sys.stderr)
            sys.exit(2)
        return

    dur = total / float(rate * (bits // 8) * channels)
    print("wrote %s: %.2f s, %.1f KB, overall peak %.0f%%" %
          (args.out, dur, total / 1024.0, overall_peak * 100))
    if overall_peak == 0.0:
        print("WARNING: stream was pure silence", file=sys.stderr)
        sys.exit(2)
    if args.play:
        subprocess.run(["afplay", args.out])


if __name__ == "__main__":
    main()
