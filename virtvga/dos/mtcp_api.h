/* mtcp_api.h - C-callable wrapper around mTCP C++ library
 * Link with mtcp_api.obj (compiled by wpp from mtcp_api.cpp).
 */
#ifndef MTCP_API_H
#define MTCP_API_H

/* Initialize mTCP stack (reads MTCPCFG env var).
 * Returns 0 on success, negative on error. */
int  mtcp_init(void);

/* Shut down mTCP stack and packet driver. */
void mtcp_shutdown(void);

/* Connect to server (dotted IP string, e.g. "192.168.178.200").
 * Blocks until connected or timeout (~10s).
 * Returns 0 on success, negative on error. */
int  mtcp_connect(const char *host, unsigned short port);

/* Send data. Returns bytes sent or negative on error. */
int  mtcp_send(const unsigned char *data, unsigned short len);

/* Non-blocking receive. Returns bytes received, 0 if none available,
 * or negative on error/disconnect. */
int  mtcp_recv(unsigned char *buf, unsigned short maxlen);

/* Process one pending packet + drive TCP timers. Call frequently. */
void mtcp_poll(void);

/* Process ALL pending packets — use in high-throughput receive loops. */
void mtcp_drain(void);

/* Returns 1 if TCP connection is established, 0 otherwise. */
int  mtcp_connected(void);

/* Close the TCP connection (blocks up to ~5s for graceful close). */
void mtcp_close(void);

/* --- Multi-socket handle API (for the unified BOXALL client) --------------
 * The single-socket calls above drive one global connection; these manage up to
 * a few independent connections addressed by handle (0..N-1). mtcp_init /
 * _shutdown / _drain stay global -- they drive the whole stack, so ONE
 * mtcp_drain() per loop services every open handle. Build with a CFG_H whose
 * TCP_MAX_SOCKETS >= the number of handles you open (boxall.cfg uses 4). */

/* Open a connection. Returns a handle >= 0, or negative on error. recvbuf is the
 * per-socket receive buffer size in bytes. Blocks (ARP + connect) like mtcp_connect. */
int  mtcp_open(const char *host, unsigned short port, unsigned short recvbuf);

/* Non-blocking recv on a handle: >0 bytes read, 0 none pending, <0 disconnect/error. */
int  mtcp_recv_h(int h, unsigned char *buf, unsigned short maxlen);

/* Send on a handle. Returns bytes sent or negative. */
int  mtcp_send_h(int h, const unsigned char *data, unsigned short len);

/* 1 if the handle's connection is established, else 0. */
int  mtcp_connected_h(int h);

/* Close + free a handle. */
void mtcp_close_h(int h);

/* --- UDP video transport (BXVU) -------------------------------------------
 * Real-time, loss-tolerant video for slow clients: no TCP window/flow-control,
 * so the 286 can never deadlock the stream -- a frame it can't keep up with is
 * simply dropped. The host (boxstream_udp_port) app-fragments each frame; this
 * shim reassembles them (latest-wins) into one completed-frame buffer. See
 * concepts/udp-video-leg.md + box_proto.h for the wire format. Requires a CFG_H
 * with COMPILE_UDP defined. */

/* Register the UDP receive handler on local `port` (returns 0, or <0 on error).
 * Datagrams whose dest port == `port` are reassembled into frames. */
int  mtcp_udp_open(unsigned short port);

/* Subscribe / keepalive: send a 4-byte "BXVU" datagram FROM `port` TO host:port
 * so the host learns our endpoint and streams video back to us. Call ~1x/sec.
 * Returns 0 on success, <0 on error. */
int  mtcp_udp_hello(const char *host, unsigned short port);

/* Poll for a COMPLETE reassembled frame. If one is ready, copies its payload to
 * dst, sets *len (payload bytes) and *kind ('G'/'S'/'T'), and returns 1; else 0.
 * Call once per loop pass after mtcp_drain(). */
int  mtcp_udp_poll(unsigned char *dst, unsigned *len, unsigned char *kind);

/* Unregister the UDP handler on `port`. */
void mtcp_udp_close(unsigned short port);

/* DIAG counters: fragments the UDP callback received, and frames it fully
 * reassembled. Distinguishes wire/driver loss (frags_rx ~0) from intra-frame
 * fragment-burst loss (frags_rx high, frames low). */
void mtcp_udp_diag(unsigned long *frags_rx, unsigned long *frames_cmp);

/* --- UDP audio (BXAU) -- loss-tolerant audio for the marginal-WiFi 286 ----
 * PCM over UDP into a jitter ring; a lost datagram becomes a brief silence gap
 * instead of the TCP path's frozen DMA loop. Mirrors the video UDP API. */
int  mtcp_audio_open(unsigned short port);                 /* register receiver  */
int  mtcp_audio_hello(const char *host, unsigned short port); /* subscribe/keepalive */
int  mtcp_audio_read(unsigned char *dst, unsigned short maxlen); /* drain jitter ring */
int  mtcp_audio_avail(void);                               /* bytes buffered (peek) */
void mtcp_audio_close(unsigned short port);
void mtcp_audio_diag(unsigned long *rx, unsigned long *gap);  /* bytes in / silence */

#endif /* MTCP_API_H */
