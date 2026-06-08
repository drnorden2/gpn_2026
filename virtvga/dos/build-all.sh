#!/usr/bin/env bash
#
# Build BOXALL.EXE -- the UNIFIED Compaq thin client (video + audio + keys in one
# cooperative DOS program) -- with OpenWatcom in Docker. Links the mTCP library +
# the multi-socket C wrapper (mtcp_api.cpp) + boxall.c.
#
# Everything is compiled with boxall.cfg so TCP_MAX_SOCKETS is 4 (three concurrent
# connections: 6400 video / 6401 audio / 6402 keys). -2 (NOT -3): the real Compaq
# is an 80286 and -3 emits 386-only opcodes that hang it (see build.sh for the full
# story). BOXALL_DEFS=-dCPQ builds the real-plasma variant (23C6h char-gen-RAM font);
# default is the DOSBox/VGA variant for the in-emulator test harness.
#
# Output: root/BOXALL.EXE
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

# Large model, 286 target, struct packing matches mTCP. boxall.cfg => 4 sockets.
CPPFLAGS=(-bt=dos -ml -2 -s -oh -ok -os -oa -ob -zp2 -zpw -zq -ei -oi+ '-DCFG_H="boxall.cfg"')
CFLAGS=(-bt=dos -ml -2 -s -oh -ok -os -oa -ob -zp2 -zpw -zq)
CFLAGS+=(${BOXALL_DEFS:-})       # e.g. BOXALL_DEFS=-dCPQ for the real plasma
INC=(-i="$MTCP/TCPINC" -i="$MTCP/INCLUDE" -i=.)

echo "== mTCP library (TCP_MAX_SOCKETS=4 via boxall.cfg) =="
for f in PACKET ARP ETH IP TCP TCPSOCKM UDP TIMER UTILS TRACE; do
  obj="mtcp_$(echo "$f" | tr 'A-Z' 'a-z').obj"
  echo "  $f.CPP -> $obj"
  ow wpp "${CPPFLAGS[@]}" "${INC[@]}" "$MTCP/TCPLIB/$f.CPP" -fo="$obj"
done
echo "  IPASM.ASM -> mtcp_ipasm.obj"
ow wasm -0 -ml "$MTCP/TCPLIB/IPASM.ASM" -fo=mtcp_ipasm.obj

echo "== client =="
echo "  mtcp_api.cpp"
ow wpp "${CPPFLAGS[@]}" "${INC[@]}" mtcp_api.cpp -fo=mtcp_api.obj
echo "  boxall.c"
ow wcc "${CFLAGS[@]}" "${INC[@]}" boxall.c -fo=boxall.obj

echo "== link =="
OBJS="boxall.obj,mtcp_api.obj,mtcp_packet.obj,mtcp_arp.obj,mtcp_eth.obj"
OBJS="$OBJS,mtcp_ip.obj,mtcp_tcp.obj,mtcp_tcpsockm.obj,mtcp_udp.obj,mtcp_timer.obj"
OBJS="$OBJS,mtcp_utils.obj,mtcp_trace.obj,mtcp_ipasm.obj"
ow wlink system dos option stack=16k option eliminate name BOXALL.EXE file "$OBJS"

rm -f *.obj
mkdir -p root
mv -f BOXALL.EXE root/BOXALL.EXE
echo "-> root/BOXALL.EXE ($(wc -c < root/BOXALL.EXE) bytes)"
