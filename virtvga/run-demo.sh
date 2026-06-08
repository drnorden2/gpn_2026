#!/usr/bin/env bash
#
# Launch the boxstream-patched DOSBox playing shareware DOOM (VGA mode 13h) in
# its attract/demo loop. The card auto-arms on graphics mode and streams
# 160x100 box pages over TCP 6400.
#
# In another terminal, watch it live:   python3 boxstream/viewer.py
#
set -euo pipefail

BUNDLE="$(cd "$(dirname "$0")" && pwd)"
BIN="${BOXSTREAM_DOSBOX:-$BUNDLE/build/dosbox-staging/build/ninja-release/dosbox}"

[ -x "$BIN" ] || { echo "Not built yet. Run ./build.sh first."; exit 1; }

cd "$BUNDLE/demo"
echo "DOOM launching (mode 13h). Box-page stream -> TCP 6400."
echo "Watch it:  python3 $BUNDLE/boxstream/viewer.py"
SDL_AUDIODRIVER=dummy "$BIN" --noprimaryconf --nolocalconf --conf boxstream-doom.conf
