#!/usr/bin/env python3
"""Send a 'panic' magic Ethernet frame to the Compaq's NIC (EtherType 0x9000),
which BOXSTOP.COM (resident TSR) acts on even while a foreground app is wedged:

  sudo /usr/bin/python3 boxstop_send.py STOP    -> Compaq injects ESC (graceful)
  sudo /usr/bin/python3 boxstop_send.py RSET    -> Compaq cold-boots (nuclear)

Raw L2 send over en0 via /dev/bpf (root). The frame is unicast to the Compaq's
Pico W MAC, so the hotspot AP should forward it; if the AP drops custom
EtherTypes we'll switch to a UDP carrier.
"""
import fcntl
import os
import struct
import subprocess
import sys

DST = bytes.fromhex("28cdc116044f")   # Compaq PicoMEM Pico W
IFACE = b"en0"
ETYPE = 0x9000
BIOCSETIF = 0x8020426c                 # _IOW('B',108, ifreq[32])
BIOCSHDRCMPLT = 0x80044275             # _IOW('B',117, u_int)


def src_mac():
    out = subprocess.run(["ifconfig", "en0"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if "\tether " in line or line.strip().startswith("ether "):
            return bytes.fromhex(line.split()[1].replace(":", ""))
    raise RuntimeError("no en0 MAC")


def main():
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "STOP").upper().encode()[:4]
    payload = cmd.ljust(46, b"\x00")           # pad to the 60-byte min frame
    frame = DST + src_mac() + struct.pack(">H", ETYPE) + payload
    fd = -1
    for i in range(256):
        try:
            fd = os.open("/dev/bpf%d" % i, os.O_RDWR)
            break
        except OSError:
            continue
    if fd < 0:
        sys.exit("no free /dev/bpf (run with sudo)")
    fcntl.ioctl(fd, BIOCSETIF, IFACE.ljust(32, b"\x00"))
    fcntl.ioctl(fd, BIOCSHDRCMPLT, struct.pack("I", 1))
    os.write(fd, frame)
    os.close(fd)
    print(f"sent {cmd.decode()} to {DST.hex(':')} via en0 ({len(frame)} bytes)")


if __name__ == "__main__":
    main()
