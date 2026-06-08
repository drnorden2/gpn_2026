#!/usr/bin/env python3
"""Protocol conformance test for the FTP-mailbox loop.

A Python stand-in for the Compaq's AGENT.BAT runs the EXACT FTP operations
(get CMD.GO / put CMD.OUT / delete CMD.GO) against the REAL FTP server, while
compaq_ctl drives it through the shared folder. Proves the Mac controller, the
file handshake, and the FTP server work end to end.

NOT an acceptance test of the DOS side -- FTP.EXE + AGENT.BAT still need an
on-Compaq (or DOSBox-networking) smoke test. This validates only the transport.
"""
import ftplib
import io
import os
import threading
import time

from compaq_ctl import send

HOST = os.environ.get("FTP_HOST", "127.0.0.1")
USER, PWD = "compaq", "compaq"


def agent_poll():
    f = ftplib.FTP()
    f.connect(HOST, 21, timeout=5)
    f.login(USER, PWD)
    try:
        if "CMD.GO" in f.nlst():
            buf = io.BytesIO()
            f.retrbinary("RETR CMD.GO", buf.write)
            cmd = buf.getvalue().decode("cp437", "replace").strip()
            resp = f"AGENT(py) ran:\r\n{cmd}\r\n".encode("cp437", "replace")
            f.storbinary("STOR CMD.OUT", io.BytesIO(resp))
            f.delete("CMD.GO")
            return True
        return False
    finally:
        try:
            f.quit()
        except Exception:
            pass


def run_agent(stop):
    while not stop.is_set():
        try:
            agent_poll()
        except Exception:
            pass
        time.sleep(0.25)


def main():
    stop = threading.Event()
    threading.Thread(target=run_agent, args=(stop,), daemon=True).start()
    try:
        out1 = send("DIR C:\\", timeout=15)
        out2 = send("VER", timeout=15)
    finally:
        stop.set()
    assert "AGENT(py) ran" in out1 and "DIR C:" in out1, f"FAIL round 1: {out1!r}"
    assert "VER" in out2, f"FAIL round 2: {out2!r}"
    print("PROTOCOL TEST OK (real FTP server, full handshake, 2 round-trips):")
    print("---- round 1 ----")
    print(out1, end="")
    print("---- round 2 ----")
    print(out2, end="")


if __name__ == "__main__":
    main()
