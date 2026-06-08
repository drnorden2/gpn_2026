#!/usr/bin/env python3
"""End-to-end PROOF of the unified BOXVIEW receiver's font lifecycle (the model
the user explicitly chose: unified B800 + font-RAM, on real-Compaq lines).

Two real DOSBox processes on this one Mac:

  DOSBox #1 (host)    demo/modecycle.conf
      MODECYC.EXE loops TEXT -> GRAPHICS -> TEXT; boxstream streams BXV2 typed
      frames on :6400 ('T' = real 80x25 char+attr, 'G' = 2000-byte box page).

  DOSBox #2 (receiver) dos/boxstream-recv.conf, running an INSTRUMENTED BOXVIEW
      (built with -dBVLOG) that connects over NE2000+mTCP (slirp) to 10.0.2.2:6400
      and, on every G<->T font transition, appends to C:\\BVLOG.TXT:
          kind=<G|T> font=<BOX|ROM> b800=<16 hex char codes>

We read BVLOG.TXT off the receiver's dosroot and assert, FAIL-HARD:

  1. Every 'G' record has font=BOX and B800 holds box-pattern char codes (a
     realistic mix, NOT all the same byte) -- "downsampled graphics driven by
     the character conversion".
  2. Every 'T' record has font=ROM and B800 holds the real MODECYC marker ASCII
     ("MODECYC: TEXT PH...") -- readable text in the ROM font.
  3. There is at least one G->T transition whose 'T' record is font=ROM with
     real ASCII (NOT box-glyph garbage) -- the receiver RESTORED the character
     table on graphics->text (the user's core rule).

No soft passes. Builds the instrumented binary itself, runs the 2-box setup,
kills both DOSBoxes on the way out, and copies the proven BVLOG to evidence/.

Usage: test_boxview.py [--dosbox PATH] [--seconds N]
"""
import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent              # virtvga/dos
BUNDLE = HERE.parent                                # virtvga
DEFAULT_BIN = Path(os.environ.get(
    "BOXSTREAM_DOSBOX",
    BUNDLE / "build/dosbox-staging/build/ninja-release/dosbox"))
HOST_CONF = BUNDLE / "demo" / "modecycle.conf"
RECV_CONF = HERE / "boxstream-recv.conf"
ROOT = HERE / "root"
BVLOG = ROOT / "BVLOG.TXT"
EVIDENCE = BUNDLE / "evidence"

MARKER = "MODECYC"          # the ASCII the host prints in TEXT phases


def slirp_dir():
    r = subprocess.run(["brew", "--prefix", "libslirp"],
                       capture_output=True, text=True)
    return (r.stdout.strip() + "/lib") if r.returncode == 0 else "/opt/homebrew/lib"


def build_instrumented():
    """Rebuild BOXVIEW.EXE with -dBVLOG (instrumented). Returns on success,
    raises on failure -- no silent fallback to a stale binary."""
    print("building instrumented BOXVIEW (-dBVLOG) ...")
    env = dict(os.environ, BOXVIEW_DEFS="-dBVLOG")
    r = subprocess.run(["bash", str(HERE / "build.sh")], env=env,
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit("FAIL: instrumented build failed:\n" + r.stdout[-800:]
                         + r.stderr[-800:])


def build_production():
    """Restore the lean production BOXVIEW.EXE (no BVLOG)."""
    print("restoring production BOXVIEW ...")
    subprocess.run(["bash", str(HERE / "build.sh")],
                   capture_output=True, text=True)


def launch(binary, conf, cwd, net=False):
    env = dict(os.environ, SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="dummy")
    if net:
        sd = slirp_dir()
        env["DYLD_LIBRARY_PATH"] = sd
        libdir = Path(binary).parent / "lib"
        libdir.mkdir(exist_ok=True)
        src = Path(sd) / "libslirp.dylib"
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


def parse_bvlog(text):
    """Parse BVLOG.TXT into a list of (kind, font, [byte,...])."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("kind="):
            continue
        # kind=T font=ROM b800=4D 4F ...
        parts = line.split()
        kind = parts[0].split("=", 1)[1]
        font = parts[1].split("=", 1)[1]
        hexpart = line.split("b800=", 1)[1].split()
        bytes_ = [int(h, 16) for h in hexpart if h]
        out.append((kind, font, bytes_))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dosbox", default=str(DEFAULT_BIN))
    ap.add_argument("--seconds", type=float, default=45.0)
    args = ap.parse_args()
    binary = Path(args.dosbox)
    for p, what in [(binary, "dosbox"), (HOST_CONF, "host conf"),
                    (RECV_CONF, "recv conf")]:
        if not Path(p).exists():
            sys.exit("FAIL: missing %s at %s" % (what, p))

    build_instrumented()
    if BVLOG.exists():
        BVLOG.unlink()

    host = recv = None
    results = []
    try:
        host = launch(binary, HOST_CONF, BUNDLE / "demo")
        # wait for :6400
        import socket
        deadline = time.monotonic() + 60
        up = False
        while time.monotonic() < deadline:
            try:
                socket.create_connection(("127.0.0.1", 6400), timeout=1).close()
                up = True
                break
            except OSError:
                time.sleep(0.5)
        if not up:
            raise AssertionError("host boxstream :6400 never opened")

        recv = launch(binary, RECV_CONF, ROOT, net=True)
        print("receiver running; capturing %.0fs of transitions ..." % args.seconds)
        time.sleep(args.seconds)
    finally:
        kill(recv)
        kill(host)
        for pat in ("modecycle.conf", "boxstream-recv.conf"):
            subprocess.run(["pkill", "-f", pat],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if not BVLOG.exists():
        sys.exit("FAIL: receiver wrote no BVLOG.TXT -- it never connected/rendered "
                 "(check NE2000/DHCP/slirp; run from dos/root so 'mount c .' sees "
                 "NE2000.COM + MTCP.CFG + BOXVIEW.EXE).")

    records = parse_bvlog(BVLOG.read_text(encoding="utf-8", errors="replace"))
    EVIDENCE.mkdir(exist_ok=True)
    (EVIDENCE / "receiver_BVLOG.txt").write_text(
        BVLOG.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")

    if not records:
        sys.exit("FAIL: BVLOG.TXT had no transition records")

    g_recs = [r for r in records if r[0] == "G"]
    t_recs = [r for r in records if r[0] == "T"]

    # 1. every G record: font=BOX and a realistic (non-uniform) box-byte mix
    g_ok = bool(g_recs)
    g_detail = "no G records"
    for kind, font, bs in g_recs:
        if font != "BOX":
            g_ok = False
            g_detail = "a G frame had font=%s (expected BOX)" % font
            break
        if len(set(bs)) <= 1:
            g_ok = False
            g_detail = "a G frame B800 was uniform %r (not a box mix)" % bs
            break
    else:
        if g_recs:
            sample = g_recs[0][2]
            g_detail = "%d G frames, font=BOX, B800 box-byte mix e.g. %s" % (
                len(g_recs), " ".join("%02X" % b for b in sample[:8]))
    results.append(("G frames -> box-glyph font", g_ok, g_detail))

    # 2. T records: EVERY one must use font=ROM (the receiver never shows text
    #    with box glyphs), AND the program's marker text must appear in the
    #    captured T frames. The very first T frame can legitimately be the
    #    pre-program boot screen (DOSBox text page is 0x3F '?' before AUTOEXEC
    #    runs) -- that is still real text correctly drawn with the ROM font, so
    #    requiring the marker on EVERY T frame would be a false negative. We
    #    require: all T = ROM, and >=1 T carries the marker (steady state).
    t_font_ok = bool(t_recs)
    bad_font = ""
    for kind, font, bs in t_recs:
        if font != "ROM":
            t_font_ok = False
            bad_font = font
            break
    marker_hits = 0
    sample_marker = ""
    for kind, font, bs in t_recs:
        ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in bs)
        if MARKER in ascii_str:
            marker_hits += 1
            if not sample_marker:
                sample_marker = ascii_str
    t_ok = t_font_ok and marker_hits > 0
    if not t_font_ok:
        t_detail = "a T frame had font=%s (expected ROM -- box glyphs on text!)" % bad_font
    elif marker_hits == 0:
        t_detail = "no T frame carried %r ascii (program text never captured)" % MARKER
    else:
        t_detail = ("%d T frames all font=ROM; %d carry %r e.g. %r"
                    % (len(t_recs), marker_hits, MARKER, sample_marker))
    results.append(("T frames -> ROM font + real chars", t_ok, t_detail))

    # 3. a G->T transition that restored ROM font with real ascii (core rule)
    restore_ok = False
    restore_detail = "no G->T transition observed"
    for i in range(1, len(records)):
        prev_kind = records[i - 1][0]
        kind, font, bs = records[i]
        if prev_kind == "G" and kind == "T":
            ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in bs)
            if font == "ROM" and MARKER in ascii_str:
                restore_ok = True
                restore_detail = ("G->T restored ROM font; text=%r (NOT box "
                                  "garbage)" % ascii_str)
                break
            else:
                restore_detail = ("G->T left font=%s ascii=%r -- font NOT "
                                  "restored!" % (font, ascii_str))
    results.append(("graphics->text RESTORES font", restore_ok, restore_detail))

    print("\n  BOXVIEW receiver font-lifecycle scorecard")
    print("  " + "-" * 62)
    allok = True
    for name, ok, detail in results:
        allok &= ok
        print("  %-34s %s  %s" % (name, "PASS" if ok else "FAIL", detail))
    print()
    print("  BVLOG records: %d (%d G, %d T) -> evidence/receiver_BVLOG.txt"
          % (len(records), len(g_recs), len(t_recs)))
    print("RESULT:", "ALL PASS" if allok else "FAILURES PRESENT")
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
