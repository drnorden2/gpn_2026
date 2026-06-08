#!/usr/bin/env bash
#
# play-host-shaded.sh -- Computer 1 (this Mac) host for SHADED, audio-synced
# remote-play. One patched DOSBox streams, bound to ALL interfaces, for a remote
# client (the real Compaq Portable III, or a second machine) to consume:
#     video  6400  (shaded 'S' frames: per-cell amber dim/full + box pattern)
#     audio  6401  (8-bit mono 11025 Hz PCM)
#     keys-in 6402 (BXK1 make/break)
#
# Audio sync: the conf sets [mixer] nosound=false and we launch with
# SDL_AUDIODRIVER=dummy, so a DUMMY audio device clocks the mixer at REAL-TIME
# (~99% vs the ~84% you get with nosound=true) and the host makes NO sound itself
# -- the remote client plays the audio. Video is headless (SDL_VIDEODRIVER=dummy);
# preview locally with boxclient if you want.
#
# DO NOT run the doom-shaded.conf with a REAL audio driver headless, or this Mac
# will play the game audio itself (echo against the client).
set -euo pipefail

BUNDLE="$(cd "$(dirname "$0")" && pwd)"
BIN="${BOXSTREAM_DOSBOX:-$BUNDLE/build/dosbox-staging/build/ninja-release/dosbox}"
CONF="$BUNDLE/demo/doom-shaded.conf"

[ -x "$BIN" ]  || { echo "patched dosbox not built -- run $BUNDLE/build.sh first" >&2; exit 1; }
[ -f "$CONF" ] || { echo "missing $CONF" >&2; exit 1; }

# First reachable LAN IP (the Compaq must be on the same subnet -- see README Wi-Fi).
lan_ip=""
for ifc in en0 en1 en2 en3 en4 en5; do
    ip="$(ipconfig getifaddr "$ifc" 2>/dev/null || true)"
    [ -n "$ip" ] && { lan_ip="$ip"; break; }
done
[ -n "$lan_ip" ] || lan_ip="<this-mac-ip>"

cat <<EOF
==================================================================
 Compaq SHADED remote-play HOST -- one DOSBox, three streams
   video 6400 (shaded)   audio 6401   keys-in 6402   (all 0.0.0.0)
   audio clock: nosound=false + dummy device => real-time, silent host
------------------------------------------------------------------
 On the real Compaq (DOS prompt, PicoMEM networking already up):
     BOXVIEW $lan_ip 6400
   (BOXVIEW.EXE for the Compaq must be the -dCPQ build -- see README)
 Preview on THIS Mac (graphical, audio out of the Mac):
     /usr/bin/python3 $BUNDLE/boxclient/boxclient.py --host 127.0.0.1
 Stop:  Ctrl-C here, or  pkill -f doom-shaded.conf
==================================================================
EOF

cd "$BUNDLE/demo"
exec env SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
    "$BIN" --noprimaryconf --nolocalconf --conf "$CONF"
