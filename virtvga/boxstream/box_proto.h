// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

#ifndef DOSBOX_BOXSTREAM_BOX_PROTO_H
#define DOSBOX_BOXSTREAM_BOX_PROTO_H

#include <cstdint>

// BXV2 -- the mode-aware box-video wire protocol (TCP :6400).
//
// THE SINGLE SOURCE OF TRUTH for the framing. The C++ sender uses this header
// directly; the Python consumers (viewer.py, boxclient/_common.py, the tests)
// and the DOS receiver (boxview.c) mirror these exact constants.
//
// On connect the server sends a 4-byte greeting "BXV2", then a stream of typed
// frames. Each frame is a 4-byte fixed header followed by its payload:
//
//   [uint8  type ]   BoxFrameType  (kind tag, redundant with 'kind' but reserved)
//   [uint8  kind ]   'G' graphics | 'T' text
//   [uint16 length]  payload length in bytes, LITTLE-ENDIAN
//   [ length bytes of payload ]
//
//   GRAPHICS ('G'): the 2000-byte box page (80x25 cells, one byte per 2x4 box;
//                   see box_encode.h). Unchanged 1-bit graphics encoding.
//   SHADED   ('S'): a 4000-byte char+attr page (same cell-interleaved layout as
//                   TEXT) where the char byte is the box PATTERN and the attr byte
//                   carries the per-cell amber INTENSITY (the plasma half-intensity
//                   lever). Identical bytes to demo/shade.py; rendered by the SAME
//                   shader as the player (demo/render.py, shading=halfcell). This is
//                   what makes the live stream multi-level instead of pure 1-bit.
//   TEXT     ('T'): the guest's 80x25 text screen as char+attr = 4000 bytes,
//                   cell-interleaved (char, attr, char, attr, ...) exactly as it
//                   lives in B800. Faithful: colours + box-drawing chars kept.
//
// The receiver infers a graphics->text / text->graphics transition purely from
// 'kind' changing, and (re)loads its font table accordingly. Both kinds are
// latest-wins (stale frames dropped); see box_stream.cpp.

namespace BoxStream {

// 4-byte connect greeting (no NUL). Bumped from the implicit BXV1 (raw 2000-byte
// pages, no greeting/header) -- this is a BREAKING change; every consumer parses
// the greeting + typed headers now.
constexpr char ProtoGreeting[4] = {'B', 'X', 'V', '2'};
constexpr int ProtoGreetingLen  = 4;

// Frame header: type(1) + kind(1) + length(2, little-endian) = 4 bytes.
constexpr int FrameHeaderLen = 4;

enum class BoxFrameType : uint8_t {
	Graphics = 0,
	Text     = 1,
	Shaded   = 2,
};

constexpr char KindGraphics = 'G';
constexpr char KindText     = 'T';
constexpr char KindShaded   = 'S';

// Payload sizes.
constexpr int GraphicsPayloadBytes = 2000; // 80x25 box page (FrameBytes)
constexpr int TextCols             = 80;
constexpr int TextRows             = 25;
constexpr int TextPayloadBytes     = TextCols * TextRows * 2; // 4000 char+attr
constexpr int ShadedPayloadBytes   = TextPayloadBytes;       // 4000 char+attr (box+amber)

// --- BXVU: the UDP video transport (real-time, loss-tolerant) --------------
//
// The video leg over UDP so a slow 286 client can never deadlock TCP flow
// control (see concepts/udp-video-leg.md). A frame's payload is the SAME bytes
// as the TCP 'G'/'S'/'T' payload above; only the framing differs. We fragment
// in the APP (not IP-level) so each datagram is one IP packet (no reassembly
// dependency). Each datagram = 8-byte header + a payload chunk:
//
//   [0]    kind      uint8   'G' | 'S' | 'T'
//   [1]    fragCnt   uint8   total fragments for this frame (1..N)
//   [2]    fragIdx   uint8   this fragment, 0..fragCnt-1
//   [3]    flags     uint8   0 (reserved)
//   [4..5] seq       uint16  frame sequence, little-endian (wraps)
//   [6..7] totalLen  uint16  full frame payload size, little-endian
//   [ chunk: up to BoxUdpChunk payload bytes; offset = fragIdx*BoxUdpChunk ]
//
// The client announces itself (and stays subscribed) by sending the 4-byte
// "BXVU" keepalive datagram to the UDP port ~1x/sec; the host streams frames to
// every endpoint heard from in the last BoxUdpClientTimeoutMs.
constexpr int  BoxUdpHeaderLen        = 8;
constexpr int  BoxUdpChunk            = 1400; // < MTU(1500) - IP(20) - UDP(8)
constexpr char BoxUdpHello[4]         = {'B', 'X', 'V', 'U'};
constexpr int  BoxUdpHelloLen         = 4;
constexpr int  BoxUdpClientTimeoutMs  = 5000;

} // namespace BoxStream

#endif // DOSBOX_BOXSTREAM_BOX_PROTO_H
