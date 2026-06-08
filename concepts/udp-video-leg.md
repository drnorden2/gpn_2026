# UDP video leg — killing the real-time A/V freeze

## Problem (measured, root-caused)

Streaming live DOOM to the Compaq Portable III (80286) freezes after 1–4 frames.
Autonomous BOXALL measurements vs the shaded+8 kHz host:

| run | frames / 53 s | fps | loop passes | underruns |
|-----|---------------|-----|-------------|-----------|
| full A/V          | 1 | ~0 | 25 400 | 9 |
| video-only (NOAUD)| 4 | ~0 | 29 435 | 0 |

The loop spins ~555×/s with CPU to spare, yet **video data stops arriving**. Both
runs died at *exactly* 53.2 s — a connection timing out, not the loop.

### Why (the chain)

The DOSBox host sends each video frame with a **blocking, reliable, in-order**
TCP write of the whole 4004-byte frame:

```cpp
// build/dosbox-staging/src/hardware/serialport/misc_util.cpp:602
const auto bytes_sent = asio::write(socket, asio::buffer(data, n), ec);
```

1. The 286 falls behind for a moment (render 4000 B + audio DMA + keys) → its TCP
   **receive window hits 0**.
2. `asio::write` blocks → the host OS enters **zero-window persist** (probes back
   off 1.5 → 3 → 6 … s). Latest-wins is *defeated*; the worker is stuck on a stale
   frame.
3. The client's video socket is **receive-only**; mTCP only piggybacks a
   window-update ACK when it has another reason to send. With no incoming data,
   nothing triggers it, so the **reopened window is never advertised back**.
4. Deadlock until the host's retransmit/persist give-up RESETs — **≈53 s**.

This is textbook **TCP head-of-line blocking for real-time media**: TCP holds
frames in-buffer until retransmission completes → the player freezes. BOXALL hits
it sooner than standalone BOXVIEW only because it drains slower (audio+keys CPU)
and uses an 8192 video recv buffer vs BOXVIEW's 16384. BOXVIEW's old "WiFi-stall
scramble" is the same bug, rarer.

## Fix — video over UDP (the right transport for real-time)

No window, no retransmit, no head-of-line block, no freeze. A late/lost frame is
simply **skipped** (latest-wins for free), and it's far less per-packet CPU on the
286 (no TCP ACK/xmit-buffer churn). Audio (8 KB/s, drains easily, reliability
avoids clicks) and keys (tiny, must be reliable) **stay on TCP** — only the heavy,
loss-tolerant video leg moves.

mTCP already ships UDP in our tree (`mtcp/.../TCPLIB/UDP.CPP`):
`Udp::sendUdp`, `Udp::registerCallback(port, handler)`. The receive handler gets
`(packet, udp)`; payload = `((uint8_t*)udp)+8`, len = `ntohs(udp->len)-8`.

### Wire protocol (app-level fragmentation, single source of truth in `box_proto.h`)

A 4000-byte frame > the ~1472-byte single-datagram limit, so we fragment **in the
app** (not IP-level — avoids relying on IP reassembly on either side; each datagram
is one IP packet). Each UDP datagram:

```
[0]    kind      uint8   'S' shaded | 'G' graphics
[1]    fragCnt   uint8   total fragments in this frame (1..N)
[2]    fragIdx   uint8   this fragment 0..fragCnt-1
[3]    flags     uint8   0 (reserved)
[4..5] seq       uint16  frame sequence (LE, wraps)
[6..7] totalLen  uint16  full frame payload size, e.g. 4000 (LE)
[ chunk: up to BoxUdpChunk (1400) payload bytes ]
```

`offset = fragIdx * BoxUdpChunk`. 4000 B → 3 datagrams (1400+1400+1200).

### Host (`box_stream.cpp`)

- New config `boxstream_udp_port` (0 = off). **TCP 6400 stays** for BOXVIEW; UDP is
  additive so we can A/B. `doom-shaded.conf` sets it to 6403.
- POSIX UDP socket bound to that port, non-blocking. Clients announce themselves by
  sending a tiny "BXVU" keepalive datagram; the host records each sender's
  `addr:port`, refreshes on every keepalive, prunes endpoints idle > 5 s.
- Each broadcast frame is fragmented + `sendto` to every live endpoint, with a
  per-frame incrementing `seq`.

### Client (`mtcp_api.cpp` shim + `boxall.c`)

- `boxall.cfg`: `#define COMPILE_UDP`, `#define UDP_MAX_CALLBACKS 2`. Link `UDP.CPP`.
- Shim: `mtcp_udp_open(port)` registers a handler that **reassembles into a static
  buffer** (bitmask of received fragIdx; ready when popcount == fragCnt; a new seq
  abandons an incomplete frame = latest-wins). `mtcp_udp_poll(dst,&len,&kind)` hands
  a complete frame to the main loop. `mtcp_udp_hello(host,port)` sends the keepalive.
- `boxall.c`: drop the video **TCP** connect + 'BXV2' greeting; instead
  `mtcp_udp_open(vport)` + send a few initial hellos, then one hello/sec. Replace the
  video recv state-machine with `if (mtcp_udp_poll(netbuf,&vlen,&vkind)) { render; }`.
  Audio + keys legs unchanged (still TCP).

### Expected result

Video can't freeze: if the 286 can't keep up, fragments/frames drop and the next
`seq` just takes over. We measure it with the existing autonomous `SECS=`/`STATS`
harness (also fixing the `SECS=` deadline parse). Success = sustained non-zero fps
that *degrades gracefully* under load instead of latching to 0.

### Fallbacks (TCP-only, don't fix the root deadlock — recorded for completeness)

Host non-blocking `asio::write` that **drops** on would-block (restores real
latest-wins), bigger client recv buffer (16384), `TCP_NODELAY` on the host.
