import os
import sys
from pathlib import Path

from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer

# Share folder shared with the Compaq Portable III over mTCP FTP.
SHARE = Path(os.environ.get("COMPAQ_SHARE", Path.home() / "compaq-share"))
HOST = os.environ.get("COMPAQ_FTP_HOST", "0.0.0.0")
PORT = int(os.environ.get("COMPAQ_FTP_PORT", "21"))
USER = os.environ.get("COMPAQ_FTP_USER", "compaq")
PASS = os.environ.get("COMPAQ_FTP_PASS", "compaq")


def main():
    SHARE.mkdir(parents=True, exist_ok=True)
    authorizer = DummyAuthorizer()
    # Full read/write for the named user; anonymous gets read-only.
    authorizer.add_user(USER, PASS, str(SHARE), perm="elradfmwMT")
    authorizer.add_anonymous(str(SHARE), perm="elr")

    handler = FTPHandler
    handler.authorizer = authorizer
    handler.banner = "Compaq Portable III share ready."
    # Same flat subnet, firewall off: a small passive range keeps things predictable.
    handler.passive_ports = range(60000, 60011)

    server = FTPServer((HOST, PORT), handler)
    server.max_cons = 16
    print(f"FTP share serving {SHARE} on {HOST}:{PORT}", flush=True)
    print(f"  login: {USER} / {PASS}  (or 'anonymous' read-only)", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except PermissionError:
        sys.exit(f"Permission denied binding port {PORT} (port <1024 needs sudo).")
