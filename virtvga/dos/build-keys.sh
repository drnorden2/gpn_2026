#!/usr/bin/env bash
#
# Build KEYSEND.EXE -- the DOS keyboard streaming SENDER -- with OpenWatcom in
# Docker, the same toolchain/flags as build.sh (BOXVIEW) / build-audio.sh
# (SBPLAY). Links the vendored mTCP library + the C-callable wrapper
# (mtcp_api.cpp) + keysend.c into a 16-bit real-mode DOS .EXE.
#
# KEYSEND hooks INT 9 and reads raw set-1 scancodes from port 0x60, so it can
# capture true make AND break events (unlike INT 16h) and stream them to the
# host boxkeys server (:6402) as BXK1 frames.
#
# Output: root/KEYSEND.EXE  (staged onto the sender DOSBox's C:)
#
set -euo pipefail
cd "$(dirname "$0")"

IMG="mmastrac/openwatcom:2021-06-01"
MTCP="mtcp/mTCP-src_2025-01-10"

if [ ! -d "$MTCP" ]; then
  echo "ERROR: mTCP source not found at virtvga/dos/$MTCP/"
  echo "  Download the GPL-3.0 mTCP source from: http://brutmanlabs.org/mTCP/"
  echo "  Extract mTCP-src_2025-01-10.zip into virtvga/dos/mtcp/"
  exit 1
fi

ow() { docker run --rm --platform linux/amd64 -v "$PWD":/src -w /src "$IMG" "$@"; }

CPPFLAGS=(-bt=dos -ml -2 -s -oh -ok -os -oa -ob -zp2 -zpw -zq -ei -oi+ '-DCFG_H="boxview.cfg"')
CFLAGS=(-bt=dos -ml -2 -s -oh -ok -os -oa -ob -zp2 -zpw -zq)
INC=(-i="$MTCP/TCPINC" -i="$MTCP/INCLUDE" -i=.)

echo "== mTCP library =="
for f in PACKET ARP ETH IP TCP TCPSOCKM TIMER UTILS TRACE; do
  obj="mtcp_$(echo "$f" | tr 'A-Z' 'a-z').obj"
  echo "  $f.CPP -> $obj"
  ow wpp "${CPPFLAGS[@]}" "${INC[@]}" "$MTCP/TCPLIB/$f.CPP" -fo="$obj"
done
echo "  IPASM.ASM -> mtcp_ipasm.obj"
ow wasm -0 -ml "$MTCP/TCPLIB/IPASM.ASM" -fo=mtcp_ipasm.obj

echo "== sender =="
echo "  mtcp_api.cpp"
ow wpp "${CPPFLAGS[@]}" "${INC[@]}" mtcp_api.cpp -fo=mtcp_api.obj
echo "  keysend.c"
ow wcc "${CFLAGS[@]}" "${INC[@]}" keysend.c -fo=keysend.obj

echo "== link =="
OBJS="keysend.obj,mtcp_api.obj,mtcp_packet.obj,mtcp_arp.obj,mtcp_eth.obj"
OBJS="$OBJS,mtcp_ip.obj,mtcp_tcp.obj,mtcp_tcpsockm.obj,mtcp_timer.obj"
OBJS="$OBJS,mtcp_utils.obj,mtcp_trace.obj,mtcp_ipasm.obj"
ow wlink system dos option stack=16k option eliminate name KEYSEND.EXE file "$OBJS"

rm -f *.obj
mkdir -p root
mv -f KEYSEND.EXE root/KEYSEND.EXE
echo "-> root/KEYSEND.EXE ($(wc -c < root/KEYSEND.EXE) bytes)"
