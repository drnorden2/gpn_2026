#!/usr/bin/env python3
"""Mac side of the FTP-mailbox control loop (Stage 1).

Writes a DOS command to CMD.GO in the shared folder, waits for the Compaq's
AGENT.BAT to run it and drop the stdout back as CMD.OUT, then returns it.

  /usr/bin/python3 compaq_ctl.py "DIR C:\\"     one-shot
  /usr/bin/python3 compaq_ctl.py                 interactive REPL
"""
import os
import sys
import time
from pathlib import Path

SHARE = Path(os.environ.get("COMPAQ_SHARE", Path.home() / "compaq-share"))
CMD_GO = SHARE / "CMD.GO"
CMD_OUT = SHARE / "CMD.OUT"


def _clean():
    for p in (CMD_GO, CMD_OUT):
        if p.exists():
            p.unlink()


def _read_when_stable(path, settle=0.12):
    """Read only after the size stops growing (avoids reading a half-uploaded file)."""
    prev = -1
    while True:
        try:
            sz = path.stat().st_size
        except FileNotFoundError:
            return None
        if sz == prev:
            return path.read_bytes()
        prev = sz
        time.sleep(settle)


def send(cmd, timeout=30.0, poll=0.25):
    SHARE.mkdir(parents=True, exist_ok=True)
    _clean()
    body = (cmd if cmd.endswith("\n") else cmd + "\n").replace("\n", "\r\n")
    tmp = SHARE / ".cmd.tmp"
    tmp.write_bytes(body.encode("cp437", "replace"))
    os.replace(tmp, CMD_GO)  # atomic publish so the agent never gets a partial file
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if CMD_OUT.exists():
            data = _read_when_stable(CMD_OUT)
            if data is not None:
                CMD_OUT.unlink(missing_ok=True)
                return data.decode("cp437", "replace")
        time.sleep(poll)
    if CMD_GO.exists():
        CMD_GO.unlink()  # withdraw the unconsumed command
    raise TimeoutError(
        f"no response in {timeout:.0f}s -- is AGENT.BAT running on the Compaq and the NIC up?")


def repl():
    print(f"compaq-ctl  share={SHARE}  (Ctrl-D to quit)")
    while True:
        try:
            cmd = input("DOS> ")
        except EOFError:
            print()
            return
        if not cmd.strip():
            continue
        try:
            print(send(cmd), end="")
        except TimeoutError as e:
            print(f"[timeout] {e}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(send(" ".join(sys.argv[1:])), end="")
    else:
        repl()
