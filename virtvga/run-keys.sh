#!/usr/bin/env bash
#
# Launch the keyboard SENDER: a second DOSBox running KEYSEND.EXE, which captures
# this box's keyboard (INT 9 hook -> true make/break) and streams it over the
# emulated NE2000 (slirp backend) + mTCP to the host boxkeys server on :6402.
#
# This is the SYMMETRIC counterpart of run-recv.sh (BOXVIEW video receiver): it
# closes the control direction of the streaming loop so the receiving box is a
# real thin client -- receive A/V (BOXVIEW/SBPLAY), send keyboard (KEYSEND).
#
# Start the host first (../play-host.sh or any conf with [boxkeys] on :6402) so
# the server is listening. The sender reaches the host via slirp's gateway alias
# 10.0.2.2. In the guest: Scroll Lock quits KEYSEND.
#
set -euo pipefail
BUNDLE="$(cd "$(dirname "$0")" && pwd)"
BIN="$BUNDLE/build/dosbox-staging/build/ninja-release/dosbox"
[ -x "$BIN" ] || { echo "Not built. Run ./build.sh first."; exit 1; }
[ -x "$BUNDLE/dos/root/KEYSEND.EXE" ] || { echo "KEYSEND not built. Run dos/build-keys.sh first."; exit 1; }

# dosbox-staging loads libslirp dynamically; make Homebrew's copy findable.
SLIRP_DIR="$(brew --prefix libslirp 2>/dev/null)/lib"
mkdir -p "$(dirname "$BIN")/lib"
ln -sf "$SLIRP_DIR/libslirp.dylib" "$(dirname "$BIN")/lib/libslirp.dylib" 2>/dev/null || true

cd "$BUNDLE/dos/root"
echo "Key sender starting. It loads NE2000.COM + DHCP, then KEYSEND 10.0.2.2 6402."
echo "Type into the DOSBox window to steer the host game; Scroll Lock quits KEYSEND."
DYLD_LIBRARY_PATH="$SLIRP_DIR" SDL_AUDIODRIVER=dummy \
  "$BIN" --noprimaryconf --nolocalconf --conf "$BUNDLE/dos/keys-send.conf"
