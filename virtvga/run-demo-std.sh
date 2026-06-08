#!/usr/bin/env bash
#
# SENDER variant: stream STOCK (unmodified-renderer) FastDoom through the card.
# Unlike run-demo.sh (the mode-13h wireframe-capable build), this runs the
# standard Mode-Y build FDOOM.EXE via the DOS/32A extender, in a loop.
#
# Note the encode setting in demo/boxstream-doom-std.conf: this build's
# attract/menu screens are dark, so it uses PERCEPTUAL space (boxstream_linear
# = false) -- linear light crushes dark content below the dither threshold.
# (The bright wireframe build in run-demo.sh looks best with linear = true.)
#
set -euo pipefail
BUNDLE="$(cd "$(dirname "$0")" && pwd)"
BIN="$BUNDLE/build/dosbox-staging/build/ninja-release/dosbox"
[ -x "$BIN" ] || { echo "Not built. Run ./build.sh first."; exit 1; }

cd "$BUNDLE/demo"
echo "Stock FDOOM.EXE (Mode-Y, DOS/32A) streaming on TCP 6400."
echo "Watch it:  python3 $BUNDLE/boxstream/viewer.py   (or ./run-recv.sh)"
SDL_AUDIODRIVER=dummy "$BIN" --noprimaryconf --nolocalconf --conf boxstream-doom-std.conf
