#!/usr/bin/env python3
"""Trigger a FOREGROUND command on the Compaq that runs in a CLEAN shell -- OUTSIDE
the agent's mTCP/nested-COMMAND context -- via the AUTOEXEC supervisor loop.

Mechanism (see bridge/agent/AUTOEXEC.BAT + AGENT.BAT):
  AUTOEXEC :SUPER -> CALL AGENT -> (agent exits on a GO.TRG flag) -> CALL TRIG.BAT
  -> loop back to AGENT. We stage TRIG.BAT (the command) + GO.TRG (flag) in the
  share; the agent's next poll fetches GO.TRG, grabs TRIG.BAT, and exits, so the
  supervisor runs TRIG.BAT with no agent FTP/mTCP underneath. When TRIG.BAT returns
  (e.g. BOXVIEW after ESC), the agent resumes polling and we regain control.

  python3 bridge/trigger.py BOXVIEW 172.20.10.11 6400
"""
import sys
import pathlib

SHARE = pathlib.Path.home() / "compaq-share"


def trigger(cmd):
    # TRIG.BAT: run the command, then nothing (return -> supervisor re-enters AGENT)
    (SHARE / "TRIG.BAT").write_bytes(("@ECHO OFF\r\n" + cmd + "\r\n").encode("ascii"))
    (SHARE / "GO.TRG").write_bytes(b"GO\r\n")          # flag the agent polls for
    print(f"staged TRIG.BAT = {cmd!r}  + GO.TRG flag -- agent hands off next poll")


if __name__ == "__main__":
    trigger(" ".join(sys.argv[1:]) if len(sys.argv) > 1 else "BOXVIEW 172.20.10.11 6400")
