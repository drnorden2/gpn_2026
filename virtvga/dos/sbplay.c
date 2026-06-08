/* SBPLAY.EXE -- DOS Sound Blaster streaming receiver (the audio half).
 *
 * Companion to BOXVIEW.EXE (video). Opens a TCP socket (mTCP) to the DOSBox
 * "boxaudio" server, reads the 12-byte BXA1 header, then plays the continuous
 * PCM stream through the Sound Blaster using 8-bit auto-init DMA double
 * buffering: the card cycles a 2*HALF byte buffer forever and raises an IRQ at
 * each HALF boundary; on each IRQ the just-finished half is refilled from the
 * socket. So the 286 only shuffles bytes network->RAM; the SB/DAC does the D/A.
 *
 * Wire format (matches ../boxaudio/box_audio.cpp): 8-bit UNSIGNED mono, the SB
 * 8-bit DMA native format -- bytes are fed to DMA with no conversion. 16-bit
 * and stereo are intentionally rejected (no silent fallback) since this v1
 * receiver implements only the low-quality default path.
 *
 * Build: ./build-audio.sh   (OpenWatcom in Docker; links the mTCP library)
 * Run:   SBPLAY <host> <port>   (defaults 10.0.2.2 6401 = DOSBox slirp host)
 *        needs a packet driver + MTCPCFG set, and a Sound Blaster (BLASTER env).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dos.h>
#include <i86.h>
#include <conio.h>

#include "mtcp_api.h"

#define HDR_LEN   12
#define HALF      4096u                 /* ~371 ms jitter buffer per half @ 11025 */
#define BUFSZ     (HALF * 2u)

/* Sound Blaster config (overridden by the BLASTER env var if present). */
static unsigned sb_base = 0x220;
static unsigned sb_irq  = 5;
static unsigned sb_dma  = 1;

/* 8-bit DMA controller port table, indexed by channel (0..3). */
static const unsigned dma_addr[4] = {0x00, 0x02, 0x04, 0x06};
static const unsigned dma_cnt[4]  = {0x01, 0x03, 0x05, 0x07};
static const unsigned dma_page[4] = {0x87, 0x83, 0x81, 0x82};

/* DMA buffer, over-allocated by one BUFSZ so we can place a BUFSZ window that
 * never crosses a 64 KB physical boundary (auto-init DMA wraps the whole
 * region, so the entire 2*HALF block must sit in one page). */
static unsigned char dma_raw[BUFSZ * 2];
static unsigned char far *dbuf;         /* aligned far pointer to the window */
static unsigned long dbuf_phys;         /* its physical (linear) address */

static volatile int  half_free[2] = {0, 0};
static volatile long underruns    = 0;
static volatile long irqs         = 0;

static void (__interrupt __far *old_isr)(void);

/* --- Sound Blaster DSP primitives --- */

static void dsp_write(unsigned char v)
{
    while (inp(sb_base + 0x0C) & 0x80) { /* wait: write-buffer ready */ }
    outp(sb_base + 0x0C, v);
}

static int dsp_reset(void)
{
    int i, t;
    outp(sb_base + 0x06, 1);
    for (i = 0; i < 8; ++i) inp(sb_base + 0x06);   /* ~3 us */
    outp(sb_base + 0x06, 0);
    for (t = 0; t < 4000; ++t) {
        if (inp(sb_base + 0x0E) & 0x80) {
            if (inp(sb_base + 0x0A) == 0xAA) return 0;
        }
    }
    return -1;
}

/* The SB 8-bit DMA completion IRQ. Reading DSP status port (base+0x0E)
 * acknowledges it on the card; then EOI the PIC. The half that just finished
 * playing is (irqs & 1): the DMA plays half 0, half 1, then wraps. */
static void __interrupt __far sb_isr(void)
{
    int done = (int)(irqs & 1);
    inp(sb_base + 0x0E);                 /* ack SB 8-bit interrupt */
    if (half_free[done]) ++underruns;    /* came around before we refilled */
    half_free[done] = 1;
    ++irqs;
    if (sb_irq >= 8) outp(0xA0, 0x20);
    outp(0x20, 0x20);
}

/* --- DMA + IRQ plumbing --- */

static void program_dma(void)
{
    unsigned off  = (unsigned)(dbuf_phys & 0xFFFF);
    unsigned page = (unsigned)((dbuf_phys >> 16) & 0xFF);
    unsigned cnt  = BUFSZ - 1;
    outp(0x0A, 0x04 | sb_dma);                       /* mask channel */
    outp(0x0C, 0x00);                                /* clear flip-flop */
    outp(0x0B, 0x58 | sb_dma);                       /* single, auto-init, read */
    outp(dma_addr[sb_dma], off & 0xFF);
    outp(dma_addr[sb_dma], (off >> 8) & 0xFF);
    outp(dma_cnt[sb_dma], cnt & 0xFF);
    outp(dma_cnt[sb_dma], (cnt >> 8) & 0xFF);
    outp(dma_page[sb_dma], page);
    outp(0x0A, sb_dma);                              /* unmask channel */
}

static void install_irq(void)
{
    unsigned vec = (sb_irq < 8) ? (0x08 + sb_irq) : (0x70 + sb_irq - 8);
    old_isr = _dos_getvect(vec);
    _dos_setvect(vec, sb_isr);
    if (sb_irq < 8) {
        outp(0x21, inp(0x21) & ~(1 << sb_irq));
    } else {
        outp(0xA1, inp(0xA1) & ~(1 << (sb_irq - 8)));
        outp(0x21, inp(0x21) & ~(1 << 2));           /* unmask cascade */
    }
}

static void remove_irq(void)
{
    unsigned vec = (sb_irq < 8) ? (0x08 + sb_irq) : (0x70 + sb_irq - 8);
    if (sb_irq < 8) outp(0x21, inp(0x21) | (1 << sb_irq));
    else            outp(0xA1, inp(0xA1) | (1 << (sb_irq - 8)));
    if (old_isr) _dos_setvect(vec, old_isr);
}

/* Place a BUFSZ window inside dma_raw that fits within one 64 KB page. */
static void align_dma_buffer(void)
{
    unsigned long base = ((unsigned long)FP_SEG(dma_raw) << 4) + FP_OFF(dma_raw);
    unsigned long next64k = (base | 0xFFFFUL) + 1;   /* first boundary > base */
    unsigned long start = ((next64k - base) >= BUFSZ) ? base : next64k;
    dbuf_phys = start;
    dbuf = (unsigned char far *)MK_FP((unsigned)(start >> 4), (unsigned)(start & 0x0F));
}

/* --- BLASTER env parse: "A220 I5 D1 H5 T6" --- */

static void parse_blaster(void)
{
    char *b = getenv("BLASTER");
    char *p;
    if (!b) return;
    for (p = b; *p; ++p) {
        if (*p == 'A' || *p == 'a') sb_base = (unsigned)strtol(p + 1, NULL, 16);
        else if (*p == 'I' || *p == 'i') sb_irq = (unsigned)atoi(p + 1);
        else if (*p == 'D' || *p == 'd') sb_dma = (unsigned)atoi(p + 1);
    }
}

/* --- helpers --- */

static int keyhit(void)
{
    unsigned far *h = (unsigned far *)MK_FP(0x40, 0x1A);
    unsigned far *t = (unsigned far *)MK_FP(0x40, 0x1C);
    return *h != *t;
}
static unsigned getkey(void) { union REGS r; r.h.ah = 0; int86(0x16, &r, &r); return r.x.ax; }
#define K_ESC 0x1B

/* Read exactly n bytes from the socket into a far buffer (blocking, pumping
 * mTCP). Returns 0 on success, -1 on disconnect, 1 on ESC abort. ESC is checked
 * every idle poll, so it is always responsive even during a WiFi stall -- the
 * caller MUST act on the 1 return (the old main loop only broke on <0, so ESC
 * was silently dropped; that is the real "ESC dead during a stall" bug). */
static int recv_exact(unsigned char far *dst, unsigned n)
{
    unsigned got = 0;
    while (got < n) {
        int r;
        mtcp_drain();
        r = mtcp_recv(dst + got, (unsigned short)(n - got));
        if (r < 0) return -1;
        if (r > 0) got += (unsigned)r;
        else if (keyhit() && (getkey() & 0xFF) == K_ESC) return 1;
    }
    return 0;
}

int main(int argc, char **argv)
{
    const char *host = (argc > 1) ? argv[1] : "10.0.2.2";
    unsigned short port = (unsigned short)((argc > 2) ? atoi(argv[2]) : 6401);
    unsigned char hdr[HDR_LEN];
    unsigned long rate;
    unsigned bits, channels;
    unsigned char tc;
    int next;

    printf("SBPLAY - Sound Blaster streaming receiver\r\n");
    parse_blaster();
    printf("SB at A%03X IRQ %u DMA %u\r\n", sb_base, sb_irq, sb_dma);

    printf("mTCP init... ");
    if (mtcp_init() != 0) { printf("FAILED (packet driver / MTCPCFG?)\r\n"); return 1; }
    printf("ok\r\nconnecting to %s:%u ... ", host, port);
    if (mtcp_connect(host, port) != 0) {
        printf("FAILED (is the boxaudio server up?)\r\n");
        mtcp_shutdown();
        return 2;
    }
    printf("connected.\r\n");

    if (recv_exact((unsigned char far *)hdr, HDR_LEN) != 0) {
        printf("no header.\r\n"); mtcp_close(); mtcp_shutdown(); return 3;
    }
    if (memcmp(hdr, "BXA1", 4) != 0) {
        printf("bad stream magic.\r\n"); mtcp_close(); mtcp_shutdown(); return 4;
    }
    rate = (unsigned long)hdr[4] | ((unsigned long)hdr[5] << 8) |
           ((unsigned long)hdr[6] << 16) | ((unsigned long)hdr[7] << 24);
    bits = hdr[8];
    channels = hdr[9];
    printf("stream: %lu Hz, %u-bit, %s\r\n", rate, bits,
           channels == 2 ? "stereo" : "mono");

    if (bits != 8 || channels != 1) {
        printf("This receiver plays 8-bit mono only. Set boxaudio_bits=8,\r\n"
               "boxaudio_stereo=false on the server.\r\n");
        mtcp_close(); mtcp_shutdown(); return 5;
    }

    if (dsp_reset() != 0) {
        printf("Sound Blaster not found at A%03X.\r\n", sb_base);
        mtcp_close(); mtcp_shutdown(); return 6;
    }

    align_dma_buffer();
    _fmemset(dbuf, 0x80, BUFSZ);             /* silence = 0x80 (unsigned PCM) */

    /* Pre-fill BOTH halves before starting playback: this is the jitter
     * buffer. ESC or disconnect here aborts cleanly. */
    printf("buffering...\r\n");
    if (recv_exact(dbuf, HALF) != 0 || recv_exact(dbuf + HALF, HALF) != 0) {
        printf("aborted before playback.\r\n");
        mtcp_close(); mtcp_shutdown(); return 7;
    }
    half_free[0] = half_free[1] = 0;
    irqs = 0;

    install_irq();
    program_dma();

    tc = (unsigned char)(256u - (1000000UL / rate));   /* SB time constant */
    dsp_write(0xD1);                                    /* speaker on */
    dsp_write(0x40); dsp_write(tc);                     /* sample rate */
    dsp_write(0x48);                                    /* set block (HALF) */
    dsp_write((HALF - 1) & 0xFF); dsp_write((HALF - 1) >> 8);
    dsp_write(0x1C);                                    /* 8-bit auto-init play */

    printf("playing (ESC to quit).\r\n");
    next = 0;
    for (;;) {
        while (!half_free[next]) {
            mtcp_drain();                               /* keep the stream live */
            if (keyhit() && (getkey() & 0xFF) == K_ESC) goto done;
        }
        half_free[next] = 0;
        { int rc = recv_exact(dbuf + (unsigned)next * HALF, HALF);
          if (rc < 0) break;        /* disconnect */
          if (rc == 1) goto done; } /* ESC -- was ignored before (only < 0 broke) */
        next ^= 1;
    }

done:
    dsp_write(0xDA);                /* exit 8-bit auto-init DMA */
    dsp_reset();                    /* stop the DAC */
    dsp_write(0xD3);                /* speaker off */
    remove_irq();
    mtcp_close();
    mtcp_shutdown();
    printf("SBPLAY stopped. blocks=%ld underruns=%ld\r\n", irqs, underruns);
    return 0;
}
