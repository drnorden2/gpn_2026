#!/usr/bin/env python3
"""Push a movie BIN from the Mac share onto the Compaq's local disk via FTP,
optionally installing it under a second name (e.g. overwrite DOOM.BIN so the
PLAYSEL chooser's D slot plays it). Mirrors keys.py's ECHO-an-FTP-script trick.

  python3 bridge/push_movie.py DOOMS.BIN DOOM.BIN     # pull DOOMS.BIN, save as DOOM.BIN

The file must already be staged in ~/compaq-share. Runs over the agent loop, so
AGENT.BAT must be polling on the Compaq first.
"""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from compaq_ctl import send, SHARE

MACIP = "172.20.10.11"          # the Mac's address on the iPhone hotspot subnet


def push(remote_name, install_as=None, timeout=180):
    """Deploy a staged file to the Compaq. CRITICAL: DELETE the targets on the box
    FIRST so that if the FTP `get` stalls (marginal WiFi), the `COPY` can't silently
    fall through to a STALE same-size file -- which passes a size check but ships the
    wrong content (this bit us hard on the shaded-Matrix polarity). After deleting we
    get fresh, copy, and the caller should read-back-verify content, not just size."""
    if not (SHARE / remote_name).exists():
        raise SystemExit(f"{remote_name} not staged in {SHARE}")
    dst = install_as or remote_name
    lines = [
        "@ECHO OFF",
        f"IF EXIST {remote_name} DEL {remote_name}",      # no stale fallback for the get
        f"IF EXIST {dst} DEL {dst}",                      # no stale fallback for the copy
        "ECHO compaq>M.FTP", "ECHO compaq>>M.FTP", "ECHO xfermode passive>>M.FTP",
        "ECHO binary>>M.FTP", f"ECHO get {remote_name}>>M.FTP", "ECHO quit>>M.FTP",
        f"FTP {MACIP} < M.FTP",
    ]
    if install_as and install_as != remote_name:
        lines.append(f"COPY {remote_name} {install_as} > NUL")
    lines.append(f"DIR {dst} > OUT.TXT")     # inline-redirect so the size is captured
    out = send("\n".join(lines), timeout=timeout)
    print(out)


if __name__ == "__main__":
    remote = sys.argv[1] if len(sys.argv) > 1 else "DOOMS.BIN"
    install = sys.argv[2] if len(sys.argv) > 2 else None
    push(remote, install)
