/* mtcp_api.cpp - C-callable wrapper around mTCP C++ TCP library
 * Compile with: wpp -ml -bt=dos -DCFG_H="virtvga.cfg" -I<TCPINC> -I<INCLUDE>
 *
 * Requires mTCP source (download from brutman.com/mTCP).
 * Packet driver must be loaded first (3C5X9PD 0x60).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dos.h>

#include "types.h"
#include "utils.h"
#include "packet.h"
#include "eth.h"
#include "arp.h"
#include "tcp.h"
#include "tcpsockm.h"
#include "udp.h"

#define BIOS_TICK (*(volatile unsigned long far *)MK_FP(0x0040, 0x006C))

static TcpSocket *g_sock = NULL;

/* --- UDP video reassembly (BXVU) ------------------------------------------
 * These constants MUST match box_proto.h (the host's single source of truth).
 * App-level fragmentation: each datagram = 8-byte header + <=1400 payload bytes;
 * offset = fragIdx * UDP_CHUNK. We reassemble into udp_buf, and on completion
 * copy to udp_ready_buf so a fragment of the NEXT frame can't corrupt a frame
 * the main loop hasn't picked up yet. The mTCP UDP callback runs synchronously
 * inside mtcp_drain() (NOT an ISR), so udp_buf/udp_ready_* need no locking. */
#define UDP_HDR       8
#define UDP_CHUNK     1400u
#define UDP_FRAMEBUF  4096u

static unsigned char  udp_buf[UDP_FRAMEBUF];        /* in-progress assembly      */
static unsigned char  udp_ready_buf[UDP_FRAMEBUF];  /* last COMPLETE frame       */
static unsigned       udp_cur_seq   = 0xFFFFu;      /* seq being assembled       */
static unsigned long  udp_frag_mask = 0;            /* received fragIdx bits     */
static unsigned       udp_frag_cnt  = 0;
static unsigned       udp_total     = 0;
static unsigned char  udp_kind      = 0;
static volatile unsigned char udp_ready = 0;        /* a frame is waiting        */
static unsigned       udp_ready_len  = 0;
static unsigned char  udp_ready_kind = 0;
static unsigned long  udp_frags_rx   = 0;           /* DIAG: handler invocations */
static unsigned long  udp_frames_cmp = 0;           /* DIAG: frames completed    */

/* mTCP UDP receive callback: packet payload begins 8 bytes past the UdpHeader;
 * its length is ntohs(udp->len) - 8 (UDP header is 8 bytes). */
static void udp_video_handler(const unsigned char *packet, const UdpHeader *udp)
{
    const unsigned char *p = ((const unsigned char *)udp) + 8;
    int plen = (int)ntohs(udp->len) - 8;
    unsigned char kind; unsigned cnt, idx, seq, tot, off; int chunk;

    /* mTCP hands the packet buffer to the UDP callback and the callback OWNS it
     * ("The user is responsible for freeing the packet." -- Udp::process). We
     * MUST Buffer_free() it on EVERY path or the 16-buffer pool leaks dry after
     * exactly PACKET_BUFFERS datagrams and reception dies. do/while(0) gives one
     * exit so the free below always runs. */
    do {
        if (plen < UDP_HDR) break;
        udp_frags_rx++;                       /* DIAG: a fragment reached mTCP    */
        kind = p[0]; cnt = p[1]; idx = p[2];
        seq  = (unsigned)p[4] | ((unsigned)p[5] << 8);
        tot  = (unsigned)p[6] | ((unsigned)p[7] << 8);
        chunk = plen - UDP_HDR;
        if (cnt == 0 || cnt > 32 || idx >= cnt) break;
        if (tot == 0 || tot > UDP_FRAMEBUF) break;
        off = idx * UDP_CHUNK;
        if (off + (unsigned)chunk > UDP_FRAMEBUF) break;

        if (seq != udp_cur_seq) {             /* new frame -> reset (latest-wins) */
            udp_cur_seq   = seq;
            udp_frag_mask = 0;
            udp_frag_cnt  = cnt;
            udp_total     = tot;
            udp_kind      = kind;
        }
        _fmemcpy((unsigned char far *)(udp_buf + off),
                 (const unsigned char far *)(p + UDP_HDR), (unsigned)chunk);
        udp_frag_mask |= (1UL << idx);
        if (udp_frag_cnt &&
            udp_frag_mask == ((1UL << udp_frag_cnt) - 1UL)) {   /* all frags in */
            _fmemcpy((unsigned char far *)udp_ready_buf,
                     (const unsigned char far *)udp_buf, udp_total);
            udp_ready_len  = udp_total;
            udp_ready_kind = udp_kind;
            udp_ready      = 1;
            udp_frames_cmp++;                 /* DIAG: a frame fully reassembled */
            udp_cur_seq    = 0xFFFFu;         /* don't re-fire on a dup fragment */
        }
    } while (0);

    Buffer_free(packet);                      /* REQUIRED: return the buffer */
}

/* --- UDP audio receive (BXAU): jitter ring with silence-fill on loss -------
 * Datagram = [seq32 LE byte-offset] + PCM. We track the next expected offset; a
 * lost datagram shows up as a forward jump in seq, which we patch with the right
 * number of silence bytes so audio TIMING never drifts -- a brief click instead
 * of the TCP path's frozen DMA loop. Constants MUST match box_audio.cpp. The
 * callback runs inside mtcp_drain() (main context, like the video one), and the
 * main loop's drain (mtcp_audio_read) is also main context -> no locking. */
#define AU_HDR    4
#define ARING     8192u                     /* ~1 s jitter buffer @ 8000 B/s     */
static unsigned char  aring[ARING];
static unsigned       a_head = 0, a_tail = 0, a_count = 0;
static unsigned long  a_expect = 0;
static unsigned char  a_started = 0;
static unsigned long  audio_rx = 0, audio_gap = 0;  /* DIAG: bytes in, silence in */

static void aring_put(const unsigned char far *src, unsigned n, int is_silence)
{
    while (n--) {
        if (a_count >= ARING) {             /* full -> drop oldest (bound latency) */
            a_tail = (a_tail + 1) & (ARING - 1);
            a_count--;
        }
        aring[a_head] = is_silence ? 0x80 : *src++;
        a_head = (a_head + 1) & (ARING - 1);
        a_count++;
    }
}

static void udp_audio_handler(const unsigned char *packet, const UdpHeader *udp)
{
    const unsigned char *p = ((const unsigned char *)udp) + 8;
    int plen = (int)ntohs(udp->len) - 8;
    unsigned long seq; int pcm; const unsigned char *pd;

    do {
        if (plen <= AU_HDR) break;
        seq = (unsigned long)p[0] | ((unsigned long)p[1] << 8) |
              ((unsigned long)p[2] << 16) | ((unsigned long)p[3] << 24);
        pcm = plen - AU_HDR;
        pd  = p + AU_HDR;
        if (!a_started) { a_expect = seq; a_started = 1; }
        if (seq > a_expect) {                       /* loss -> silence-fill gap */
            unsigned long gap = seq - a_expect;
            if (gap > ARING) { a_expect = seq; }    /* huge -> resync, no flood */
            else { aring_put(0, (unsigned)gap, 1); audio_gap += gap; a_expect += gap; }
        } else if (seq < a_expect) {                /* late/dup */
            unsigned long behind = a_expect - seq;
            if (behind >= (unsigned long)pcm) break;
            pd += (unsigned)behind; pcm -= (int)behind; seq = a_expect;
        }
        aring_put((const unsigned char far *)pd, (unsigned)pcm, 0);
        audio_rx += (unsigned long)pcm;
        a_expect = seq + (unsigned long)pcm;
    } while (0);

    Buffer_free(packet);
}

extern "C" {

int mtcp_init(void) {
    printf("[mtcp:parseEnv]\r\n"); fflush(stdout);   /* fflush: rule out buffering */
    if (Utils::parseEnv() != 0) return -1;
    printf("[mtcp:initStack]\r\n"); fflush(stdout);
    if (Utils::initStack(TCP_MAX_SOCKETS, TCP_MAX_XMIT_BUFS, NULL, NULL))
        return -2;
    printf("[mtcp:ok]\r\n"); fflush(stdout);
    return 0;
}

void mtcp_shutdown(void) {
    Utils::endStack();
}

int mtcp_connect(const char *host, unsigned short port) {
    IpAddr_t addr;
    int a, b, c, d;
    int8_t rc;

    if (sscanf(host, "%d.%d.%d.%d", &a, &b, &c, &d) != 4) return -1;
    addr[0] = a; addr[1] = b; addr[2] = c; addr[3] = d;

    g_sock = TcpSocketMgr::getSocket();
    if (!g_sock) return -2;

    /* Pre-resolve ARP — ensures SYN goes out with correct dest MAC */
    {
        EthAddr_t ethAddr;
        unsigned long deadline = BIOS_TICK + 18 * 10;
        while (1) {
            if (Arp::resolve(addr, ethAddr) == 0) break;
            PACKET_PROCESS_SINGLE;
            Arp::driveArp();
            if (BIOS_TICK > deadline) {
                TcpSocketMgr::freeSocket(g_sock);
                g_sock = NULL;
                return -4;
            }
        }
    }

    /* Receive buffer required before connect */
    g_sock->setRecvBuffer(16384);

    /* srcPort: vary to avoid TIME_WAIT collisions, stay above 1024 */
    {
        uint16_t srcPort = 2048 + (BIOS_TICK & 0x1FFF);
        rc = g_sock->connect(srcPort, addr, port, 10000ul);
    }
    if (rc != 0) {
        TcpSocketMgr::freeSocket(g_sock);
        g_sock = NULL;
        return -3;
    }
    return 0;
}

int mtcp_send(const unsigned char *data, unsigned short len) {
    if (!g_sock || !g_sock->isEstablished()) return -1;
    return g_sock->send((uint8_t *)data, len);
}

int mtcp_recv(unsigned char *buf, unsigned short maxlen) {
    if (!g_sock) return -1;
    return g_sock->recv(buf, maxlen);
}

void mtcp_poll(void) {
    PACKET_PROCESS_SINGLE;
    Tcp::drivePackets();
}

/* Process ALL pending packets — critical for high-throughput streaming.
 * PACKET_PROCESS_SINGLE only handles one packet per call.
 * At 10Mbps, packets arrive faster than single-poll can drain. */
void mtcp_drain(void) {
    uint8_t i;
    for (i = 0; i < PACKET_BUFFERS; i++) {
        PACKET_PROCESS_SINGLE;
    }
    Tcp::drivePackets();
}

int mtcp_connected(void) {
    if (!g_sock) return 0;
    return g_sock->isEstablished() ? 1 : 0;
}

void mtcp_close(void) {
    if (!g_sock) return;
    g_sock->close();  /* blocking — drives packets internally */
    TcpSocketMgr::freeSocket(g_sock);
    g_sock = NULL;
}

/* --- Multi-socket handle API ---------------------------------------------- */

#define MTCP_MAXH 4
static TcpSocket *g_socks[MTCP_MAXH] = { NULL, NULL, NULL, NULL };

/* Resolve + connect one socket (same sequence as mtcp_connect). srcPort is varied
 * per handle so three near-simultaneous opens don't collide on the same 4-tuple. */
static TcpSocket *do_open(IpAddr_t addr, unsigned short port,
                          unsigned short recvbuf, int handle) {
    TcpSocket *s = TcpSocketMgr::getSocket();
    if (!s) return NULL;

    {
        EthAddr_t ethAddr;
        unsigned long deadline = BIOS_TICK + 18 * 10;
        while (1) {
            if (Arp::resolve(addr, ethAddr) == 0) break;
            PACKET_PROCESS_SINGLE;
            Arp::driveArp();
            if (BIOS_TICK > deadline) { TcpSocketMgr::freeSocket(s); return NULL; }
        }
    }

    s->setRecvBuffer(recvbuf);
    {
        uint16_t srcPort = (uint16_t)(2048 + (BIOS_TICK & 0x1FFF) + handle * 137);
        if (s->connect(srcPort, addr, port, 10000ul) != 0) {
            TcpSocketMgr::freeSocket(s);
            return NULL;
        }
    }
    return s;
}

int mtcp_open(const char *host, unsigned short port, unsigned short recvbuf) {
    IpAddr_t addr;
    int a, b, c, d, h = -1, i;
    if (sscanf(host, "%d.%d.%d.%d", &a, &b, &c, &d) != 4) return -1;
    addr[0] = a; addr[1] = b; addr[2] = c; addr[3] = d;
    for (i = 0; i < MTCP_MAXH; i++) if (!g_socks[i]) { h = i; break; }
    if (h < 0) return -9;
    g_socks[h] = do_open(addr, port, recvbuf, h);
    return g_socks[h] ? h : -3;
}

int mtcp_recv_h(int h, unsigned char *buf, unsigned short maxlen) {
    if (h < 0 || h >= MTCP_MAXH || !g_socks[h]) return -1;
    return g_socks[h]->recv(buf, maxlen);
}

int mtcp_send_h(int h, const unsigned char *data, unsigned short len) {
    if (h < 0 || h >= MTCP_MAXH || !g_socks[h] || !g_socks[h]->isEstablished())
        return -1;
    return g_socks[h]->send((uint8_t *)data, len);
}

int mtcp_connected_h(int h) {
    if (h < 0 || h >= MTCP_MAXH || !g_socks[h]) return 0;
    return g_socks[h]->isEstablished() ? 1 : 0;
}

void mtcp_close_h(int h) {
    if (h < 0 || h >= MTCP_MAXH || !g_socks[h]) return;
    g_socks[h]->close();
    TcpSocketMgr::freeSocket(g_socks[h]);
    g_socks[h] = NULL;
}

/* --- UDP video transport (BXVU) ------------------------------------------- */

int mtcp_udp_open(unsigned short port) {
    udp_ready = 0; udp_cur_seq = 0xFFFFu; udp_frag_mask = 0;
    return (Udp::registerCallback(port, udp_video_handler) != 0) ? -1 : 0;
}

int mtcp_udp_hello(const char *host, unsigned short port) {
    IpAddr_t addr; EthAddr_t eth; int a, b, c, d;
    static unsigned char hello[4] = { 'B', 'X', 'V', 'U' };
    if (sscanf(host, "%d.%d.%d.%d", &a, &b, &c, &d) != 4) return -1;
    addr[0] = a; addr[1] = b; addr[2] = c; addr[3] = d;
    if (Arp::resolve(addr, eth) != 0) {     /* not cached: kick ARP, retry later */
        Arp::driveArp();
        return -2;
    }
    return (Udp::sendUdp(addr, port, port, 4, hello, 0) < 0) ? -3 : 0;
}

int mtcp_udp_poll(unsigned char *dst, unsigned *len, unsigned char *kind) {
    if (!udp_ready) return 0;
    _fmemcpy((unsigned char far *)dst,
             (const unsigned char far *)udp_ready_buf, udp_ready_len);
    *len  = udp_ready_len;
    *kind = udp_ready_kind;
    udp_ready = 0;
    return 1;
}

void mtcp_udp_close(unsigned short port) {
    Udp::unregisterCallback(port);
}

/* DIAG: how many UDP fragments mTCP's callback saw, and how many frames fully
 * reassembled. frags_rx near 0 => packets lost on the wire/driver before mTCP;
 * frags_rx high but frames low => intra-frame fragment loss (burst drops). */
void mtcp_udp_diag(unsigned long *frags_rx, unsigned long *frames_cmp) {
    if (frags_rx)   *frags_rx   = udp_frags_rx;
    if (frames_cmp) *frames_cmp = udp_frames_cmp;
}

/* --- UDP audio (BXAU) ----------------------------------------------------- */

int mtcp_audio_open(unsigned short port) {
    a_head = a_tail = a_count = 0; a_expect = 0; a_started = 0;
    audio_rx = audio_gap = 0;
    return (Udp::registerCallback(port, udp_audio_handler) != 0) ? -1 : 0;
}

int mtcp_audio_hello(const char *host, unsigned short port) {
    IpAddr_t addr; EthAddr_t eth; int a, b, c, d;
    static unsigned char hello[4] = { 'B', 'X', 'A', 'U' };
    if (sscanf(host, "%d.%d.%d.%d", &a, &b, &c, &d) != 4) return -1;
    addr[0] = a; addr[1] = b; addr[2] = c; addr[3] = d;
    if (Arp::resolve(addr, eth) != 0) { Arp::driveArp(); return -2; }
    return (Udp::sendUdp(addr, port, port, 4, hello, 0) < 0) ? -3 : 0;
}

/* Drain up to maxlen PCM bytes from the jitter ring into dst (far). Returns the
 * count moved (0 if the ring is empty -- caller silence-fills the remainder). */
int mtcp_audio_read(unsigned char *dst, unsigned short maxlen) {
    unsigned char far *d = (unsigned char far *)dst;
    unsigned n = (a_count < maxlen) ? a_count : maxlen;
    unsigned got = n;
    while (n--) {
        *d++ = aring[a_tail];
        a_tail = (a_tail + 1) & (ARING - 1);
        a_count--;
    }
    return (int)got;
}

/* Bytes currently buffered in the jitter ring (peek, no drain). The caller fills
 * a DMA half only when a whole half is available -> always real audio, never a
 * partial half padded with drifting silence. */
int mtcp_audio_avail(void) {
    return (int)a_count;
}

void mtcp_audio_close(unsigned short port) {
    Udp::unregisterCallback(port);
}

void mtcp_audio_diag(unsigned long *rx, unsigned long *gap) {
    if (rx)  *rx  = audio_rx;
    if (gap) *gap = audio_gap;
}

} /* extern "C" */
