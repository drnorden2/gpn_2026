#!/usr/bin/env bash
#
# Launch the box-page RECEIVER: a second DOSBox running BOXVIEW.EXE, which
# connects over the emulated NE2000 (slirp backend) + mTCP to the boxstream
# server on the host and renders the live stream in VGA mode 13h.
#
# Start the sender first (./run-demo.sh) so the server is listening on 6400.
# The receiver reaches the host through slirp's gateway alias 10.0.2.2.
#
set -euo pipefail
BUNDLE="$(cd "$(dirname "$0")" && pwd)"
BIN="$BUNDLE/build/dosbox-staging/build/ninja-release/dosbox"
[ -x "$BIN" ] || { echo "Not built. Run ./build.sh first."; exit 1; }
[ -x "$BUNDLE/dos/root/BOXVIEW.EXE" ] || { echo "BOXVIEW not built. Run dos/build.sh first."; exit 1; }

# dosbox-staging loads libslirp dynamically; make Homebrew's copy findable.
SLIRP_DIR="$(brew --prefix libslirp 2>/dev/null)/lib"
mkdir -p "$(dirname "$BIN")/lib"
ln -sf "$SLIRP_DIR/libslirp.dylib" "$(dirname "$BIN")/lib/libslirp.dylib" 2>/dev/null || true

cd "$BUNDLE/dos/root"
echo "Receiver starting. It loads NE2000.COM + DHCP, then BOXVIEW 10.0.2.2 6400."
DYLD_LIBRARY_PATH="$SLIRP_DIR" SDL_AUDIODRIVER=dummy \
  "$BIN" --noprimaryconf --nolocalconf --conf "$BUNDLE/dos/boxstream-recv.conf"
