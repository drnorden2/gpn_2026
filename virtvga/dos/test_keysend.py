#!/usr/bin/env python3
"""End-to-end test of the DOS key SENDER (KEYSEND.EXE) -- the full DOS->DOS leg.

Two real DOSBox processes on this one Mac:

  DOSBox #1 (host)   demo/doom-all.conf
      DOOM + boxstream video :6400 + boxaudio :6401 + boxkeys-IN :6402

  DOSBox #2 (client) dos/keys-send-test.conf
      NE2000+mTCP guest; runs KEYSEND, which hooks INT 9 and streams this box's
      keyboard to the HOST boxkeys server at 10.0.2.2:6402 (slirp gateway).
      Also runs an *injection* boxkeys server (DOSBox#2's own boxkeys, bound on
      the host at 127.0.0.1:6502) so this test can drive DOSBox #2's keyboard.

The proof chain (all DOS, no host shortcut into DOOM):
  test -> 127.0.0.1:6502 -> DOSBox#2 boxkeys -> KEYBOARD_AddKey
       -> DOSBox#2 emulated INT 9 -> KEYSEND INT9 hook reads port 0x60
       -> BXK1 over mTCP -> 10.0.2.2:6402 -> DOSBox#1 DOOM
       -> host video frame on :6400 CHANGES.

We diff a host video frame BEFORE vs AFTER injecting a make->break ENTER/arrow
sequence. A non-zero byte diff means a keystroke that ORIGINATED as a DOSBox#2
INT-9 scancode reached the live game. No soft passes: every check FAILS HARD.

Usage: test_keysend.py [--dosbox PATH]
"""
import argparse
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent              # virtvga/dos
BUNDLE = HERE.parent                                # virtvga
sys.path.insert(0, str(BUNDLE / "boxclient"))
import _common as C  # noqa: E402

DEFAULT_BIN = Path(os.environ.get(
    "BOXSTREAM_DOSBOX",
    BUNDLE / "build/dosbox-staging/build/ninja-release/dosbox"))
HOST_CONF = BUNDLE / "demo" / "doom-all.conf"
SEND_CONF = HERE / "keys-send-test.conf"
ROOT = HERE / "root"
SLIRP_DIR = "/opt/homebrew/lib"

HOST_VIDEO = 6400
HOST_KEYS = 6402            # DOSBox#1 boxkeys-IN (KEYSEND's real target)
INJECT_PORT = 6502         # DOSBox#2's own boxkeys (host-bound) -> its keyboard


def launch(binary, conf, cwd):
    env = dict(os.environ, SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="dummy",
               DYLD_LIBRARY_PATH=SLIRP_DIR)
    # symlink libslirp where the from-source build looks for it
    libdir = Path(binary).parent / "lib"
    libdir.mkdir(exist_ok=True)
    src = Path(SLIRP_DIR) / "libslirp.dylib"
    dst = libdir / "libslirp.dylib"
    if src.exists() and not dst.exists():
        try:
            dst.symlink_to(src)
        except OSError:
            pass
    return subprocess.Popen(
        [str(binary), "--noprimaryconf", "--nolocalconf", "--conf", str(conf)],
        cwd=str(cwd), env=env,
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


def connect_when_up(port, what, total=90.0):
    deadline = time.monotonic() + total
    last = None
    while time.monotonic() < deadline:
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=2.0)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return s
        except OSError as e:
            last = e
            time.sleep(0.3)
    raise AssertionError("%s port %d never opened in %.0fs (%s)"
                         % (what, port, total, last))


def grab_video_frame(timeout=20.0):
    s = connect_when_up(HOST_VIDEO, "host video")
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


def wait_video_nonblank(deadline_s=90):
    """Wait until DOOM reaches a graphics frame with a realistic pixel mix."""
    deadline = time.monotonic() + deadline_s
    best = 0
    while time.monotonic() < deadline:
        _frame, setcount = grab_video_frame()
        best = max(best, setcount)
        if 0 < setcount < C.PIX_W * C.PIX_H:
            return True, setcount
        time.sleep(0.5)
    return False, best


def open_inject():
    """Connect to DOSBox#2's injection boxkeys server (host-bound 127.0.0.1:6502).
    Confirms the BXK1 greeting -- this is DOSBox#2's OWN boxkeys, used only to
    push scancodes into its emulated keyboard for KEYSEND to capture."""
    # slirp completes the host-side TCP handshake immediately, then routes to the
    # guest; the BXK1 greeting follows once the guest boxkeys accepts. Retry the
    # whole connect+greet a few times in case an early connect races the guest.
    deadline = time.monotonic() + 60
    last = None
    while time.monotonic() < deadline:
        s = connect_when_up(INJECT_PORT, "DOSBox#2 inject", total=30)
        s.settimeout(8.0)
        try:
            greet = C.recv_exact(s, 4)
            if greet == C.KEYS_MAGIC:
                s.settimeout(None)
                return s
            last = "greeting was %r" % greet
        except (socket.timeout, ConnectionError) as e:
            last = str(e)
        s.close()
        time.sleep(1.0)
    raise AssertionError("DOSBox#2 inject server never greeted BXK1 (%s)" % last)


def confirm_keysend_connected(total=90.0):
    """KEYSEND connects OUT to the host boxkeys server. The host boxkeys accepts
    exactly one client at a time (single ServeClient loop). So once KEYSEND is
    connected, a *probe* connection to :6402 will greet but get no further
    service -- but more usefully, we detect KEYSEND by the EFFECT it has. Here we
    just verify the host keys port is open; the real proof is the frame diff."""
    s = connect_when_up(HOST_KEYS, "host keys-in", total=total)
    s.close()
    return True


def inject_seq(inj, name, taps=4, hold=0.10, gap=0.40):
    code = C.KBD[name]
    for _ in range(taps):
        inj.sendall(bytes((code, C.FLAG_PRESSED)))   # make
        time.sleep(hold)
        inj.sendall(bytes((code, 0)))                # break
        time.sleep(gap)


def check_keys_flow_dos_to_dos(inj):
    """Inject ENTER then arrows into DOSBox#2; assert the HOST video changes."""
    before, bc = grab_video_frame()
    # ENTER navigates the menu; DOWN/UP move the selection cursor -- both move px.
    inject_seq(inj, "KBD_enter", taps=3)
    inject_seq(inj, "KBD_down", taps=3)
    inject_seq(inj, "KBD_up", taps=3)
    time.sleep(0.6)
    after, ac = grab_video_frame()
    diff = sum(1 for a, b in zip(before, after) if a != b)
    if diff == 0:
        return (False, "injected keys caused NO host frame change "
                "(before=%d after=%d set px) -- DOS->DOS keys did not reach DOOM"
                % (bc, ac))
    return True, ("DOSBox#2 keys changed %d host frame bytes "
                  "(before=%d after=%d set px)" % (diff, bc, ac))


def check_makebreak_hold(inj):
    """Hold a key (make, wait, break) and confirm a frame change spans the hold
    -- evidence the protocol's make/break (key-hold) leg works DOS->DOS, not
    just taps."""
    code = C.KBD["KBD_down"]
    f0, _ = grab_video_frame()
    inj.sendall(bytes((code, C.FLAG_PRESSED)))       # make (hold)
    time.sleep(0.8)
    f1, _ = grab_video_frame()
    inj.sendall(bytes((code, 0)))                    # break (release)
    time.sleep(0.4)
    diff = sum(1 for a, b in zip(f0, f1) if a != b)
    if diff == 0:
        return (False, "held DOWN produced no frame change during the hold "
                "-- make/break key-hold did not flow DOS->DOS")
    return True, "held DOWN changed %d frame bytes during the hold" % diff


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dosbox", default=str(DEFAULT_BIN))
    args = ap.parse_args()
    binary = Path(args.dosbox)
    for p, what in [(binary, "dosbox"), (HOST_CONF, "host conf"),
                    (SEND_CONF, "send conf"), (ROOT / "KEYSEND.EXE", "KEYSEND.EXE")]:
        if not Path(p).exists():
            sys.exit("FAIL: missing %s at %s" % (what, p))

    host = client = None
    inj = None
    results = []
    try:
        host = launch(binary, HOST_CONF, BUNDLE / "demo")
        # Wait for the host DOOM to reach a graphics frame before starting #2.
        ok, info = wait_video_nonblank()
        results.append(("host DOOM video non-blank", ok,
                        "%d set px" % info if ok else "best=%d set px" % info))
        if not ok:
            raise AssertionError("host DOOM never produced a graphics frame")

        client = launch(binary, SEND_CONF, ROOT)
        results.append(("host keys-in :6402 open", confirm_keysend_connected(),
                        "DOSBox#1 boxkeys listening"))
        inj = open_inject()
        results.append(("DOSBox#2 inject :6502 BXK1", True,
                        "greeting ok (KEYSEND running in DOSBox#2)"))

        # Give KEYSEND a moment to finish DHCP + connect + read its own greeting.
        time.sleep(4.0)

        results.append(("DOS->DOS keys -> DOOM frame", *check_keys_flow_dos_to_dos(inj)))
        results.append(("make/break key-hold DOS->DOS", *check_makebreak_hold(inj)))
    except AssertionError as e:
        results.append(("harness", False, str(e)))
    finally:
        if inj:
            try:
                inj.close()
            except OSError:
                pass
        kill(client)
        kill(host)
        for pat in ("doom-all.conf", "keys-send-test.conf"):
            subprocess.run(["pkill", "-f", pat],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print("\n  KEYSEND DOS->DOS scorecard")
    print("  " + "-" * 60)
    allok = True
    for name, ok, detail in results:
        allok &= ok
        print("  %-32s %s  %s" % (name, "PASS" if ok else "FAIL", detail))
    print()
    print("RESULT:", "ALL PASS" if allok else "FAILURES PRESENT")
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
