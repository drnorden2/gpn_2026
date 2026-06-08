#!/usr/bin/env python3
"""boxclient.py -- unified GRAPHICAL client for remote DOOM (Computer 2).

One pygame window, three concurrent TCP connections to the host's single patched
DOSBox:
    video  6400 : 2000-byte box pages -> 160x100 mono bitmap, upscaled & blitted
    audio  6401 : BXA1 header -> raw PCM piped to ffplay (the proven --live path)
    keys   6402 : pygame KEYDOWN -> make, KEYUP -> break  (TRUE key-hold!)

The key-hold is the playability win: because pygame reports key-RELEASE (a TTY
can't), holding Up actually walks and holding Alt strafes for real -- unlike the
terminal sender which can only tap. Map pygame keysyms -> KBD_KEYS via the real
keymap.py table.

Install pygame (client-only dep) with Apple's python:
    /usr/bin/python3 -m pip install pygame
Homebrew Python 3.14 is broken on this Mac (README), so use /usr/bin/python3.

    python3 boxclient.py --host <mac-ip> [--scale 4]

Clean quit (window close or Esc-not-forwarded? no -- Esc IS forwarded to DOOM;
use the window close button or Ctrl-Q) tears down all sockets + kills ffplay.
"""
import argparse
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _common as C  # noqa: E402

try:
    import pygame
except ImportError:
    sys.exit("boxclient.py needs pygame. Install with:\n"
             "    /usr/bin/python3 -m pip install pygame")

# pygame keysym -> KBD_KEYS name. Focused table for DOOM play.
PG2KBD = {
    pygame.K_UP: "KBD_up", pygame.K_DOWN: "KBD_down",
    pygame.K_LEFT: "KBD_left", pygame.K_RIGHT: "KBD_right",
    pygame.K_LCTRL: "KBD_leftctrl", pygame.K_RCTRL: "KBD_rightctrl",
    pygame.K_LALT: "KBD_leftalt", pygame.K_RALT: "KBD_rightalt",
    pygame.K_LSHIFT: "KBD_leftshift", pygame.K_RSHIFT: "KBD_rightshift",
    pygame.K_SPACE: "KBD_space", pygame.K_RETURN: "KBD_enter",
    pygame.K_ESCAPE: "KBD_esc", pygame.K_TAB: "KBD_tab",
    pygame.K_BACKSPACE: "KBD_backspace",
    pygame.K_MINUS: "KBD_minus", pygame.K_EQUALS: "KBD_equals",
    pygame.K_COMMA: "KBD_comma", pygame.K_PERIOD: "KBD_period",
}
for _c in "abcdefghijklmnopqrstuvwxyz":
    PG2KBD[getattr(pygame, "K_" + _c)] = "KBD_" + _c
for _d in "0123456789":
    PG2KBD[getattr(pygame, "K_" + _d)] = "KBD_" + _d


class VideoThread(threading.Thread):
    """Reads BXV2 typed frames; keeps the latest decoded bitmap (latest-wins).
    GRAPHICS frames decode to the 160x100 box bitmap. TEXT frames are decoded to
    the same bitmap via an 8x8 glyph rasterisation of the real characters, so the
    window shows readable text when the guest is at a prompt (mode-aware)."""
    def __init__(self, host):
        super().__init__(daemon=True)
        self.sock = C.connect_retry(host, 6400, "video")
        C.read_greeting(self.sock)
        # connect_retry left a 2s timeout for a fast-fail handshake; the stream
        # itself must tolerate legitimate gaps (mode/wad transitions), so go
        # blocking now -- otherwise a >2s quiet patch kills the video thread.
        self.sock.settimeout(None)
        self.lock = threading.Lock()
        self.latest = None          # flat 160x100 bytes of 0/1
        self.running = True

    def run(self):
        try:
            while self.running:
                kind, payload = C.read_frame(self.sock)
                if kind == C.KIND_TEXT:
                    val = ("T", C.text_render(payload))  # 25-line string
                else:
                    # 'G' (1-bit) or 'S' (shaded char+attr): keep the RAW bytes;
                    # the main loop renders them through the one shader (render.py).
                    val = (kind, payload)
                with self.lock:
                    self.latest = val
        except (ConnectionError, OSError):
            self.running = False

    def get(self):
        with self.lock:
            return self.latest

    def close(self):
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass


class AudioThread(threading.Thread):
    """BOUNDED-LATENCY PCM playback so audio stays in sync with the latest-wins
    video. A sounddevice callback pulls from a ring buffer the socket thread fills:
      - OVERFLOW (we got ahead / buffered too much) -> drop the OLDEST bytes down to
        a small target. This is the key to sync: latency can never grow past the cap,
        so audio tracks 'now' instead of drifting seconds behind (the ffplay problem).
      - UNDERRUN (source slower than real-time -- DOSBox can dip below 11025 B/s) ->
        emit 8-bit-centre silence (0x80) for the missing frames; no click-from-garbage.
    Replaces the unbounded `-> ffplay` pipe, whose internal queue grew without limit."""
    LATENCY_CAP_S = 0.20     # hard ceiling on audio latency (drop oldest past this)
    LATENCY_TGT_S = 0.08     # after a drop, leave this much buffered (jitter margin)

    def __init__(self, host):
        super().__init__(daemon=True)
        self.sock = C.connect_retry(host, 6401, "audio")
        rate, bits, ch = C.parse_audio_header(
            C.recv_exact(self.sock, C.AUDIO_HEADER_LEN))
        self.sock.settimeout(None)  # blocking after handshake (tolerate gaps)
        if bits != 8 or ch != 1:
            raise ValueError(
                "boxclient audio expects 8-bit mono (BXA1); got %d-bit %dch"
                % (bits, ch))
        import sounddevice as sd
        self.rate = rate
        self.silence = 0x80                      # u8 PCM centre = silence
        self.cap = int(rate * self.LATENCY_CAP_S)
        self.tgt = int(rate * self.LATENCY_TGT_S)
        self.buf = bytearray()
        self.lock = threading.Lock()
        self.dropped = 0
        self.stream = sd.RawOutputStream(
            samplerate=rate, channels=1, dtype="uint8",
            blocksize=512, latency="low", callback=self._cb)
        self.stream.start()
        print("audio: %d Hz 8-bit mono -> sounddevice (latency cap %dms)"
              % (rate, int(self.LATENCY_CAP_S * 1000)))
        self.running = True

    def _cb(self, outdata, frames, time_info, status):
        # 1 byte per frame (u8 mono). Pull what we have; pad with silence.
        with self.lock:
            n = min(frames, len(self.buf))
            chunk = bytes(self.buf[:n])
            del self.buf[:n]
        if n < frames:
            chunk += bytes([self.silence]) * (frames - n)
        outdata[:] = chunk

    def run(self):
        try:
            while self.running:
                data = self.sock.recv(4096)
                if not data:
                    break
                with self.lock:
                    self.buf.extend(data)
                    if len(self.buf) > self.cap:
                        # Drop OLDEST to cap latency -> audio jumps to ~now (synced).
                        excess = len(self.buf) - self.tgt
                        del self.buf[:excess]
                        self.dropped += excess
        except OSError:
            pass

    def close(self):
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:
            pass


class KeySender:
    """Sends make (KEYDOWN) / break (KEYUP) events -> true key-hold."""
    def __init__(self, host):
        self.sock = C.connect_retry(host, 6402, "keys")
        greet = C.recv_exact(self.sock, 4)
        if greet != C.KEYS_MAGIC:
            raise ConnectionError("keys: bad greeting %r (expected BXK1)" % greet)
        self.sock.settimeout(None)  # send-only after handshake
        print("keys: connected (BXK1) -- KEYDOWN=make, KEYUP=break")

    def send(self, kbd_name, pressed):
        code = C.KBD[kbd_name]
        self.sock.sendall(bytes((code & 0xFF,
                                 C.FLAG_PRESSED if pressed else 0)))

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def blit_frame(screen, kind, payload):
    """Render a 'G' (1-bit) or 'S' (shaded, per-cell amber half-intensity) frame
    through the ONE shader (demo/render.py, plasma look) -- the exact expansion the
    offline player uses -- then scale-blit it to the window. This is what makes the
    live view show the SAME shades as the player instead of a private mono blit."""
    rgb = C.render_rgb(kind, payload, geometry="x4", look="plasma")  # (400,640,3)
    h, w = rgb.shape[:2]
    surf = pygame.image.frombuffer(rgb.tobytes(), (w, h), "RGB")
    if screen.get_size() != (w, h):
        surf = pygame.transform.scale(surf, screen.get_size())
    screen.blit(surf, (0, 0))


def blit_text(screen, text, font):
    """Render a 25-line text-mode page as real characters (mode-aware: this is
    the 'when in text mode transfer the normal text' view)."""
    screen.fill((0, 0, 0))
    w, h = screen.get_size()
    line_h = max(1, h // C.ROWS)
    y = 0
    for line in text.split("\n"):
        surf = font.render(line.rstrip(), True, (200, 200, 200))
        surf = pygame.transform.scale(surf, (w, line_h))
        screen.blit(surf, (0, y))
        y += line_h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--scale", type=int, default=4)
    args = ap.parse_args()

    video = VideoThread(args.host)
    audio = AudioThread(args.host)
    keys = KeySender(args.host)
    video.start()
    audio.start()

    pygame.init()
    w, h = C.PIX_W * args.scale, C.PIX_H * args.scale
    screen = pygame.display.set_mode((w, h))
    pygame.display.set_caption("boxclient -- remote DOOM (%s)" % args.host)
    pygame.font.init()
    txtfont = pygame.font.SysFont("monospace", max(8, h // C.ROWS))
    clock = pygame.time.Clock()

    running = True
    try:
        while running:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    running = False
                elif ev.type in (pygame.KEYDOWN, pygame.KEYUP):
                    # Ctrl-Q quits the client (not forwarded).
                    if (ev.type == pygame.KEYDOWN and ev.key == pygame.K_q
                            and (ev.mod & pygame.KMOD_CTRL)):
                        running = False
                        break
                    name = PG2KBD.get(ev.key)
                    if name:
                        keys.send(name, ev.type == pygame.KEYDOWN)
            latest = video.get()
            if latest is not None:
                kind, data = latest
                if kind == "T":
                    blit_text(screen, data, txtfont)
                else:                     # 'G' or 'S' -> the one shader
                    blit_frame(screen, kind, data)
                pygame.display.flip()
            if not video.running:
                print("video stream ended", file=sys.stderr)
                running = False
            clock.tick(60)
    finally:
        keys.close()
        video.close()
        audio.close()
        pygame.quit()


if __name__ == "__main__":
    main()
