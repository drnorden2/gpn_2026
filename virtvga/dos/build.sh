#!/usr/bin/env bash
#
# Build BOXVIEW.EXE -- the DOS box-page streaming client -- with OpenWatcom in
# Docker (same toolchain image the demo player uses, ../../demo/run_movie.py).
# Links the mTCP library (source vendored in mtcp/) + the C-callable wrapper
# (mtcp_api.cpp) + boxview.c into a 16-bit real-mode DOS .EXE.
#
# The image's entrypoint execs one Watcom tool per `docker run`, so we drive it
# per-command from the host (no shell inside the container).
#
# Output: root/BOXVIEW.EXE  (staged onto the receiver DOSBox's C:)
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

# Large model (mTCP needs far code+data). -2 == 286 target: the REAL Compaq Portable
# III is an 80286, and -3 (386) emits 386-only opcodes (32-bit regs for the DHCP
# time_t/long math in parseEnv) that are INVALID on a 286 -> instant hang. mTCP itself
# supports 8086/286, so -2 is correct here. (DOSBox is 386+, which is why -3 "worked"
# in emulation and masked this.) struct packing (-zp2) matches mTCP.
CPPFLAGS=(-bt=dos -ml -2 -s -oh -ok -os -oa -ob -zp2 -zpw -zq -ei -oi+ '-DCFG_H="boxview.cfg"')
CFLAGS=(-bt=dos -ml -2 -s -oh -ok -os -oa -ob -zp2 -zpw -zq)
# BOXVIEW_DEFS=-dBVLOG builds the instrumented receiver that appends a font
# transition log to BVLOG.TXT (used by test_boxview.py to prove the font
# lifecycle). Empty by default -> the lean production binary.
CFLAGS+=(${BOXVIEW_DEFS:-})
INC=(-i="$MTCP/TCPINC" -i="$MTCP/INCLUDE" -i=.)

echo "== mTCP library =="
for f in PACKET ARP ETH IP TCP TCPSOCKM TIMER UTILS TRACE; do
  obj="mtcp_$(echo "$f" | tr 'A-Z' 'a-z').obj"
  echo "  $f.CPP -> $obj"
  ow wpp "${CPPFLAGS[@]}" "${INC[@]}" "$MTCP/TCPLIB/$f.CPP" -fo="$obj"
done
echo "  IPASM.ASM -> mtcp_ipasm.obj"
ow wasm -0 -ml "$MTCP/TCPLIB/IPASM.ASM" -fo=mtcp_ipasm.obj

echo "== client =="
echo "  mtcp_api.cpp"
ow wpp "${CPPFLAGS[@]}" "${INC[@]}" mtcp_api.cpp -fo=mtcp_api.obj
echo "  boxview.c"
ow wcc "${CFLAGS[@]}" "${INC[@]}" boxview.c -fo=boxview.obj

echo "== link =="
OBJS="boxview.obj,mtcp_api.obj,mtcp_packet.obj,mtcp_arp.obj,mtcp_eth.obj"
OBJS="$OBJS,mtcp_ip.obj,mtcp_tcp.obj,mtcp_tcpsockm.obj,mtcp_timer.obj"
OBJS="$OBJS,mtcp_utils.obj,mtcp_trace.obj,mtcp_ipasm.obj"
ow wlink system dos option stack=16k option eliminate name BOXVIEW.EXE file "$OBJS"

rm -f *.obj
mkdir -p root
mv -f BOXVIEW.EXE root/BOXVIEW.EXE
echo "-> root/BOXVIEW.EXE ($(wc -c < root/BOXVIEW.EXE) bytes)"
