#!/usr/bin/env python3
"""keysend.py -- send terminal keystrokes to a DOSBox boxkeys server.

The remote-control SENDER on Computer 2. Companion to ``boxstream``/``boxaudio``
(which stream video/audio FROM the patched DOSBox); this sends keystrokes TO it
so you can steer the running program (e.g. DOOM: arrows, Ctrl=fire, Alt=strafe,
Space, Esc, Enter, number keys).

Wire protocol (BXK1): on connect the server sends 4 bytes 'BXK1'; we then send a
stream of 2-byte events -- byte0 = KBD_KEYS code (see keymap.py), byte1 = flags
(bit0 = pressed). Make/break is explicit.

KEY-UP LIMITATION (honest, not a fudge): a cooked/raw terminal delivers only key
*presses*, never key *releases*. So for each keypress we send a make and then,
after a short fixed hold, a break -- a "tap". Holding a key in the terminal just
auto-repeats taps. This is fine for menus and aimed movement but is NOT true
key-hold; for sustained DOOM strafing you feel the repeat gaps. The hold is
``--hold`` (default 60 ms). True hold needs a real key-up source (a GUI client),
not a bare TTY.

POSIX only (termios). On Windows termios is absent; this prints a clear note and
exits. (A Windows port would use msvcrt.getch + its own escape decoding.)
"""
import argparse
import os
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from keymap import KBD, CHAR_TO_KBD  # noqa: E402

FLAG_PRESSED = 0x01
MAGIC = b"BXK1"

# ANSI escape sequences -> KBD name. Arrow keys + a few editing keys.
ESCAPE_MAP = {
    "[A": "KBD_up",
    "[B": "KBD_down",
    "[C": "KBD_right",
    "[D": "KBD_left",
    "[H": "KBD_home",
    "[F": "KBD_end",
    "[2~": "KBD_insert",
    "[3~": "KBD_delete",
    "[5~": "KBD_pageup",
    "[6~": "KBD_pagedown",
}

# Single control/whitespace bytes -> KBD name.
SIMPLE_MAP = {
    "\r": "KBD_enter",
    "\n": "KBD_enter",
    "\x7f": "KBD_backspace",
    "\x08": "KBD_backspace",
    "\t": "KBD_tab",
    " ": "KBD_space",
}


def event(code, pressed):
    return bytes((code & 0xFF, FLAG_PRESSED if pressed else 0))


class Sender:
    def __init__(self, sock, hold_s):
        self.sock = sock
        self.hold_s = hold_s

    def _send(self, name, pressed):
        self.sock.sendall(event(KBD[name], pressed))

    def tap(self, name):
        self._send(name, True)
        time.sleep(self.hold_s)
        self._send(name, False)

    def tap_with_modifier(self, mod_name, name):
        self._send(mod_name, True)
        self.tap(name)
        self._send(mod_name, False)


def map_byte(ch):
    """Map one ordinary (non-escape) input char to a KBD name, or None."""
    if ch in SIMPLE_MAP:
        return SIMPLE_MAP[ch]
    if ch in CHAR_TO_KBD:
        return CHAR_TO_KBD[ch]
    # Uppercase letters: send the base key (shift handled separately if needed).
    low = ch.lower()
    if low in CHAR_TO_KBD:
        return CHAR_TO_KBD[low]
    return None


def read_key(fd):
    """Read one logical key from the tty: a single byte, or an ESC sequence."""
    ch = os.read(fd, 1).decode("latin-1")
    if ch != "\x1b":
        return ("char", ch)
    # Possible escape sequence. Read the rest non-greedily.
    seq = ""
    # Peek: if nothing follows quickly, it's a bare ESC.
    import select
    r, _, _ = select.select([fd], [], [], 0.02)
    if not r:
        return ("esc", None)
    seq += os.read(fd, 1).decode("latin-1")
    if seq[0] == "[" or seq[0] == "O":
        while True:
            r, _, _ = select.select([fd], [], [], 0.02)
            if not r:
                break
            nxt = os.read(fd, 1).decode("latin-1")
            seq += nxt
            if nxt.isalpha() or nxt == "~":
                break
    return ("seq", seq)


def run_loop(sender, fd, quit_key):
    print("keysend: type to control DOSBox. Ctrl-fire = hold Ctrl mapping is per "
          "tap. Quit = '%s'.\r" % quit_key)
    while True:
        kind, val = read_key(fd)
        if kind == "char":
            if not val:  # empty read at EOF / detached tty
                return
            if val == quit_key:
                return
            # Treat Ctrl-letters: terminal sends 0x01..0x1a for Ctrl-A..Z.
            o = ord(val)
            if 1 <= o <= 26 and val not in ("\r", "\n", "\t", "\x08"):
                letter = chr(o + 96)  # 1 -> 'a'
                if letter in CHAR_TO_KBD:
                    sender.tap_with_modifier("KBD_leftctrl", CHAR_TO_KBD[letter])
                    continue
            name = map_byte(val)
            if name:
                sender.tap(name)
        elif kind == "esc":
            sender.tap("KBD_esc")
        elif kind == "seq" and val:
            name = ESCAPE_MAP.get(val)
            if name:
                sender.tap(name)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=6402)
    ap.add_argument("--hold", type=float, default=0.06,
                    help="make->break hold in seconds (terminal can't see key-up)")
    ap.add_argument("--quit", default="`",
                    help="quit key (default backtick; sent to nothing)")
    args = ap.parse_args()

    try:
        import termios
        import tty
    except ImportError:
        print("keysend.py needs POSIX termios; on Windows use a GUI client "
              "(msvcrt port not implemented).", file=sys.stderr)
        return 2

    sock = socket.create_connection((args.host, args.port), timeout=5)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    greeting = sock.recv(4)
    if greeting != MAGIC:
        print("server did not greet with BXK1 (got %r) -- wrong port/host?"
              % greeting, file=sys.stderr)
        return 3
    print("connected to %s:%d (BXK1)\r" % (args.host, args.port))

    sender = Sender(sock, args.hold)
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        run_loop(sender, fd, args.quit)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sock.close()
        print("\nkeysend: closed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
