#!/usr/bin/env python3
"""boxclient_tty.py -- zero-dep TERMINAL client for remote DOOM (Computer 2).

SSH-friendly fallback to the pygame client. One terminal:
    * a render thread draws box pages as Unicode Braille (reuses viewer.render)
    * an ffplay subprocess plays the audio (reuses the player.py --live path)
    * the main loop reads raw stdin and forwards keys as TAPS (reuses keysend's
      tap logic: make + short timed break)

TAPS, NOT HOLDS -- honest caveat: a TTY delivers only key *presses*, never
*releases*, so we cannot do true key-hold here. Holding Up just auto-repeats
taps (gaps you feel when strafing). That terminal limitation is exactly WHY the
pygame boxclient.py exists -- it sees KEYUP and sends real make/break holds.

POSIX only (termios). No pygame needed.

    python3 boxclient_tty.py --host <mac-ip> [--hold 0.06]
"""
import argparse
import socket
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

# Reuse keysend.py's exact mapping + Sender tap logic (don't re-derive).
sys.path.insert(0, str(C.VIRTVGA / "boxkeys"))
import keysend  # noqa: E402


class VideoRender(threading.Thread):
    """Draws each box page as braille, latest-wins display."""
    def __init__(self, host):
        super().__init__(daemon=True)
        self.sock = C.connect_retry(host, 6400, "video")
        C.read_greeting(self.sock)
        self.running = True

    def run(self):
        sys.stdout.write("\x1b[2J")
        try:
            while self.running:
                kind, payload = C.read_frame(self.sock)
                body = (C.braille_render(payload) if kind == C.KIND_GRAPHICS
                        else C.text_render(payload))
                sys.stdout.write("\x1b[H" + body + "\n")
                sys.stdout.flush()
        except (ConnectionError, OSError):
            self.running = False

    def close(self):
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass


class AudioPipe(threading.Thread):
    """BXA1 -> ffplay, same as player.py --live."""
    def __init__(self, host):
        super().__init__(daemon=True)
        import subprocess
        self.sock = C.connect_retry(host, 6401, "audio")
        rate, bits, ch = C.parse_audio_header(
            C.recv_exact(self.sock, C.AUDIO_HEADER_LEN))
        fmt = "u8" if bits == 8 else "s16le"
        layout = "stereo" if ch == 2 else "mono"
        self.ff = subprocess.Popen(
            ["ffplay", "-hide_banner", "-loglevel", "error", "-nodisp",
             "-autoexit", "-f", fmt, "-ar", str(rate), "-ch_layout", layout,
             "-i", "-"], stdin=subprocess.PIPE)
        self.running = True

    def run(self):
        try:
            while self.running:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                self.ff.stdin.write(chunk)
        except (OSError, BrokenPipeError):
            pass

    def close(self):
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass
        try:
            self.ff.stdin.close()
        except OSError:
            pass
        self.ff.terminate()
        try:
            self.ff.wait(timeout=3)
        except Exception:
            self.ff.kill()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=6402)
    ap.add_argument("--hold", type=float, default=0.06)
    ap.add_argument("--quit", default="`")
    args = ap.parse_args()

    try:
        import termios
        import tty
    except ImportError:
        sys.exit("boxclient_tty.py needs POSIX termios; use the pygame "
                 "boxclient.py on Windows.")

    video = VideoRender(args.host)
    audio = AudioPipe(args.host)

    ksock = socket.create_connection((args.host, args.port), timeout=5)
    ksock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    if ksock.recv(4) != C.KEYS_MAGIC:
        sys.exit("keys: server did not greet with BXK1 -- wrong host/port?")

    video.start()
    audio.start()
    sender = keysend.Sender(ksock, args.hold)
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        # Reuse keysend.run_loop verbatim: stdin -> taps (make + timed break).
        keysend.run_loop(sender, fd, args.quit)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        video.close()
        audio.close()
        ksock.close()
        sys.stdout.write("\x1b[?25h\nboxclient_tty: closed.\n")


if __name__ == "__main__":
    main()
