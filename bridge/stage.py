#!/usr/bin/env python3
"""Stage the DOS agent files into the share (as CRLF) and print the one-time
Compaq bootstrap steps."""
import os
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARE = Path(os.environ.get("COMPAQ_SHARE", Path.home() / "compaq-share"))
AGENT = HERE / "agent"
TEXT_FILES = ["AGENT.BAT", "GETGO.FTP", "PUTOUT.FTP", "AUTOEXEC.BAT"]
BIN_FILES = ["WAITKEY.COM", "SCRDUMP.COM", "KEYIN.COM"]
FILES = TEXT_FILES + BIN_FILES


def mac_ip():
    try:
        ip = subprocess.run(["ipconfig", "getifaddr", "en0"],
                            capture_output=True, text=True).stdout.strip()
        return ip or "172.20.10.11"
    except Exception:
        return "172.20.10.11"


def main():
    SHARE.mkdir(parents=True, exist_ok=True)
    for f in TEXT_FILES:  # normalize to DOS CRLF
        crlf = (AGENT / f).read_text().replace("\r\n", "\n").replace("\n", "\r\n")
        (SHARE / f).write_bytes(crlf.encode("cp437", "replace"))
        print(f"staged {f} (text/CRLF) -> {SHARE / f}")
    for f in BIN_FILES:  # raw bytes, no translation
        shutil.copyfile(AGENT / f, SHARE / f)
        print(f"staged {f} (binary) -> {SHARE / f}")
    ip = mac_ip()
    print(f"\nOne-time bootstrap on the Compaq (Mac IP = {ip}):\n")
    print("  C:\\> CD \\")
    print(f"  C:\\> FTP {ip}")
    print("        user: compaq   pass: compaq")
    print("        get AGENT.BAT")
    print("        get GETGO.FTP")
    print("        get PUTOUT.FTP")
    print("        quit")
    print(f"  C:\\> SET MACIP={ip}")
    print("  C:\\> AGENT")
    print('\nThen on the Mac:  /usr/bin/python3 bridge/compaq_ctl.py "DIR C:\\"')


if __name__ == "__main__":
    main()
