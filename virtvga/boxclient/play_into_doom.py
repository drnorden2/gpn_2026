#!/usr/bin/env python3
"""play_into_doom.py -- end-to-end "keypress our way into DOOM from the client".

The most convincing proof of the whole loop: drive the real boxkeys protocol
(:6402) exactly as a client does, navigating DOOM from its title screen ->
main menu -> skill select -> a live level, while a probe on the video stream
(:6400, BXV2) captures the screen at each step. Saves a PNG per step and
asserts the screen actually PROGRESSED (FAIL HARD if a keypress changed nothing).

This is the human-style test: we literally play into the game from the client,
not an abstract frame diff.

  /usr/bin/python3 play_into_doom.py [--host H] [--no-launch] [--keep]

By default it launches its own host DOSBox (demo/doom-all.conf, headless) and
tears it down after. With a host already running (play-host.sh), use --no-launch
and point --host at it. Needs PIL (Apple /usr/bin/python3 has it).

NOTE: never run this while another DOSBox is live -- stacked cycles=max DOSBoxes
saturate the host CPU and can crash it (see README gotchas).
"""
import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent                 # virtvga/boxclient
BUNDLE = HERE.parent                                    # virtvga
sys.path.insert(0, str(HERE))
import _common as C  # noqa: E402

DOSBOX = Path(os.environ.get(
    "BOXSTREAM_DOSBOX",
    BUNDLE / "build/dosbox-staging/build/ninja-release/dosbox"))
CONF = BUNDLE / "demo" / "doom-all.conf"
OUTDIR = HERE / "doom_steps"
VIDEO_PORT, KEYS_PORT = 6400, 6402


HOSTLOG = OUTDIR / "host.log"


def launch():
    # Note: NO SDL_AUDIODRIVER=dummy here on purpose -- we want to prove the
    # bare config path (the conf's [mixer] nosound=true) is what keeps the
    # host silent to the Mac, not an env override the real launcher lacks.
    env = dict(os.environ, SDL_VIDEODRIVER="dummy")
    OUTDIR.mkdir(exist_ok=True)
    log = open(HOSTLOG, "wb")
    return subprocess.Popen(
        [str(DOSBOX), "--noprimaryconf", "--nolocalconf", "--conf", str(CONF)],
        cwd=str(CONF.parent), env=env,
        stdout=log, stderr=subprocess.STDOUT,
        start_new_session=True)


def kill(proc):
    if proc and proc.poll() is None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=5)


def grab(vsock, timeout=15.0):
    """Read frames until a GRAPHICS page; return (pixels, set_count)."""
    vsock.settimeout(timeout)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        kind, payload = C.read_frame(vsock)
        if kind == C.KIND_GRAPHICS:
            pix = C.decode_frame_to_pixels(payload)
            return pix, sum(pix)
    raise AssertionError("no GRAPHICS frame within %.0fs" % timeout)


def save_png(pix, name):
    from PIL import Image
    img = Image.frombytes("L", (C.PIX_W, C.PIX_H),
                          bytes(255 if p else 0 for p in pix))
    img = img.resize((C.PIX_W * 4, C.PIX_H * 4), Image.NEAREST)
    OUTDIR.mkdir(exist_ok=True)
    out = OUTDIR / ("%s.png" % name)
    img.save(out)
    return out


def tap(ksock, name, hold=0.08):
    code = C.KBD[name]
    ksock.sendall(bytes((code, C.FLAG_PRESSED)))
    time.sleep(hold)
    ksock.sendall(bytes((code, 0)))


def hold_key(ksock, name, dur):
    code = C.KBD[name]
    ksock.sendall(bytes((code, C.FLAG_PRESSED)))
    time.sleep(dur)
    ksock.sendall(bytes((code, 0)))


def diff(a, b):
    return sum(1 for x, y in zip(a, b) if x != y)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--no-launch", action="store_true",
                    help="connect to an already-running host instead of launching")
    ap.add_argument("--keep", action="store_true",
                    help="leave the launched DOSBox running on exit")
    args = ap.parse_args()

    if not args.no_launch and not DOSBOX.exists():
        sys.exit("FAIL: dosbox not built at %s (run ../build.sh)" % DOSBOX)

    proc = None if args.no_launch else launch()
    try:
        v = C.connect_retry(args.host, VIDEO_PORT, "video", timeout_total=90)
        C.read_greeting(v)
        k = C.connect_retry(args.host, KEYS_PORT, "keys", timeout_total=30)
        if C.recv_exact(k, 4) != C.KEYS_MAGIC:
            sys.exit("FAIL: keys server did not greet BXK1")
        print("connected: video :%d (BXV2), keys :%d (BXK1)\n"
              "keypressing our way into DOOM:" % (VIDEO_PORT, KEYS_PORT))

        def cap(label):
            pix, setpx = grab(v)
            out = save_png(pix, label)
            print("  %-14s set_px=%-5d -> %s" % (label, setpx, out.name))
            return pix

        # DOOM auto-advances from the title into an attract DEMO before the
        # client even connects, and ENTER during a demo does NOT open a menu --
        # that was the earlier false pass (all frames were demo footage). ESC
        # summons the main menu from ANY state (title/demo/game), so it is the
        # reliable entry point. Shareware has one episode, so New Game -> skill
        # select directly. Then we PROVE steering by HOLDING a turn key: the 3D
        # view must rotate a lot (make-on-down / break-on-up = a real hold).
        attract = cap("1_attract")
        tap(k, "KBD_esc"); time.sleep(1.6)
        menu = cap("2_menu")
        tap(k, "KBD_enter"); time.sleep(1.4)           # New Game -> skill menu
        cap("3_skill")
        tap(k, "KBD_enter"); time.sleep(2.4)           # default skill -> E1M1
        ingame = cap("4_ingame")
        hold_key(k, "KBD_right", 1.3); time.sleep(0.5)  # HOLD turn right
        turn_r = cap("5_turn_right")
        hold_key(k, "KBD_left", 1.3); time.sleep(0.5)   # HOLD turn left back
        turn_l = cap("6_turn_left")

        menu_open = diff(attract, menu)
        entered = diff(menu, ingame)
        steer_r = diff(ingame, turn_r)
        steer_l = diff(turn_r, turn_l)
        print("\n  state changes (pixels):")
        print("    attract->menu (ESC)     %d px" % menu_open)
        print("    menu->ingame (2x ENTER) %d px" % entered)
        print("    HOLD turn-right         %d px" % steer_r)
        print("    HOLD turn-left          %d px" % steer_l)

        # Honest, strong assertions -- no passing on demo-animation noise.
        if menu_open < 120:
            sys.exit("FAIL: ESC did not summon the DOOM menu (only %d px changed)"
                     " -- keys not reaching the game, or stuck in attract."
                     % menu_open)
        if entered < 120:
            sys.exit("FAIL: New Game did not enter a level (menu->ingame %d px)"
                     % entered)
        # The decisive proof of the whole project: a HELD key from the client
        # steers the player -- turning must redraw most of the 3D viewport.
        best_turn = max(steer_r, steer_l)
        if best_turn < 400:
            sys.exit("FAIL: holding a turn key barely changed the view (%d px) --"
                     " key-hold steering NOT demonstrated" % best_turn)
        v.close()
        k.close()
        # Audio-silence evidence: the host (no SDL_AUDIODRIVER override here)
        # must report nosound mode -> it opened no Mac audio device.
        if proc is not None and HOSTLOG.exists():
            log = HOSTLOG.read_text(errors="replace")
            if "nosound" in log.lower() and "disabled" in log.lower():
                line = next((ln for ln in log.splitlines()
                             if "nosound" in ln.lower()), "")
                print("\n  audio-silence: host reports -> %s" % line.strip())
            else:
                print("\n  audio-silence: WARN -- no 'nosound disabled' line in "
                      "host log (%s); check the host isn't using the Mac speakers"
                      % HOSTLOG.name)
        print("\nRESULT: PASS -- ESC opened the menu, 2x ENTER entered E1M1, and "
              "a HELD turn key from the client rotated the view %d px (steering "
              "proven). PNGs in %s/" % (best_turn, OUTDIR.name))
    finally:
        if proc and not args.keep:
            kill(proc)
            subprocess.run(["pkill", "-f", "doom-all.conf"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
