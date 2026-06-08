#!/usr/bin/env bash
#
# play-host.sh -- Computer 1 (this Mac) side of remote DOOM.
#
# Launches ONE patched DOSBox with demo/doom-all.conf, which arms all three
# streams at once:
#     video box-pages OUT  -> TCP 6400
#     mixed PCM audio  OUT  -> TCP 6401
#     keystrokes        IN  <- TCP 6402
# Then prints this Mac's LAN IP and the EXACT client command to run on Computer 2.
#
# NOTE: these are HOST-side TCP servers binding all interfaces (0.0.0.0). Real
# clients (boxclient.py on Computer 2) connect to them DIRECTLY over the LAN --
# there is NO slirp / NE2000 / in-emulator networking involved here. (slirp was
# only needed for the in-DOSBox receiver in virtvga/dos/.) So a second machine
# just needs to reach this Mac's IP on 6400/6401/6402.
#
set -euo pipefail

BUNDLE="$(cd "$(dirname "$0")" && pwd)"
BIN="${BOXSTREAM_DOSBOX:-$BUNDLE/build/dosbox-staging/build/ninja-release/dosbox}"
CONF="$BUNDLE/demo/doom-all.conf"

if [ ! -x "$BIN" ]; then
    echo "ERROR: patched dosbox not found / not executable at:" >&2
    echo "  $BIN" >&2
    echo "Build it first:  $BUNDLE/build.sh" >&2
    exit 1
fi
[ -f "$CONF" ] || { echo "ERROR: missing conf $CONF" >&2; exit 1; }

# Find the reachable LAN IP (first interface that has one).
lan_ip=""
for ifc in en0 en1 en2 en3 en4 en5; do
    ip="$(ipconfig getifaddr "$ifc" 2>/dev/null || true)"
    if [ -n "$ip" ]; then lan_ip="$ip"; break; fi
done
[ -n "$lan_ip" ] || lan_ip="<this-mac-ip>"

echo "=================================================================="
echo " Compaq remote-DOOM HOST (Computer 1) -- one DOSBox, three streams"
echo "   video 6400  +  audio 6401  +  keys-in 6402   (all on 0.0.0.0)"
echo "------------------------------------------------------------------"
echo " On Computer 2 (graphical, playable -- true key-hold):"
echo "     python3 virtvga/boxclient/boxclient.py --host $lan_ip"
echo " Or zero-dep terminal fallback (taps, not holds; SSH-friendly):"
echo "     python3 virtvga/boxclient/boxclient_tty.py --host $lan_ip"
echo "------------------------------------------------------------------"
echo " Loopback (everything on THIS Mac):  --host 127.0.0.1"
echo " Stop:  Ctrl-C here, or  pkill -f doom-all.conf"
echo "=================================================================="

cd "$BUNDLE/demo"
exec "$BIN" --noprimaryconf --nolocalconf --conf "$CONF"
