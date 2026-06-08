/* BOXALL.EXE -- UNIFIED Compaq thin-client: video + audio + keyboard in ONE
 * single-tasking DOS program. Merges BOXVIEW (video receiver), SBPLAY (audio
 * receiver) and KEYSEND (keyboard sender) so the real Portable III can do the
 * full remote-play experience at once -- the piece DOS single-tasking made
 * impossible as three separate .EXEs.
 *
 * THREE concurrent mTCP sockets via the handle API (mtcp_open/_recv_h/_send_h):
 *     6400  video  IN   -- BXV2 typed frames -> box font + B800 (+23C6h shading)
 *     6401  audio  IN   -- BXA1 PCM -> SB 8-bit auto-init DMA double-buffer
 *     6402  keys   OUT  -- INT 9 scancodes -> BXK1 make/break events
 *
 * COOPERATIVE main loop -- everything NON-BLOCKING so no leg starves another:
 *   - one mtcp_drain() per iteration services all three sockets;
 *   - VIDEO is a frame-assembly state machine: it accumulates a frame across
 *     iterations and renders ONLY a COMPLETE frame -- it never blocks on a
 *     half-received frame and never paints a partial one (this is exactly the
 *     "BOXVIEW scrambles/freezes when the WiFi stalls" bug, designed out here);
 *   - AUDIO refills the just-freed DMA half a little each pass (partial recv),
 *     so a slow socket can't block video/keys -- the SB/DAC keeps playing;
 *   - KEYS drains the INT 9 ISR ring and sends one event per pass.
 * Quit = SCROLL LOCK (so ESC and every other key pass through to the game).
 *
 * Build (286!):  ./build-all.sh        (default = DOSBox; -dCPQ = real plasma)
 *   The -2 (NOT -3) target is mandatory -- 386 opcodes hang the Compaq's 286.
 * Run:  BOXALL <host> [vport aport kport]   (defaults 6400 6401 6402)
 *       needs a packet driver + MTCPCFG set, and a Sound Blaster (BLASTER env).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dos.h>
#include <i86.h>
#include <conio.h>

#include "mtcp_api.h"
#include "keymap_sc.h"

#define BIOS_TICK (*(volatile unsigned long far *) MK_FP(0x0040, 0x006C))  /* 18.2 Hz */

/* ===== shared / video ====================================================== */
#define COLS    80
#define ROWS    25
#define CELLS   (COLS * ROWS)              /* 2000 */
#define TBYTES  (CELLS * 2)                /* 4000 = char+attr page (S/T)       */
#define TSEG    0xB800
#define HDRLEN  4                          /* [type][kind][len-lo][len-hi]      */
#define KIND_G  'G'
#define KIND_S  'S'
#define KIND_T  'T'

static unsigned char boxfont[256 * 16];
static unsigned char romfont[256 * 16];    /* the BIOS text font, saved at start */
static unsigned char netbuf[TBYTES];       /* one video frame payload           */

enum { FONT_NONE = 0, FONT_BOX, FONT_ROM };
static int font_state = FONT_NONE;
static int hi_state   = -1;                /* 23C6h half-intensity: -1/0/1      */

static void build_box_font(void)
{
    int n, r, brow;
    for (n = 0; n < 256; n++)
        for (r = 0; r < 16; r++) {
            brow = r >> 2;
            boxfont[n * 16 + r] = (unsigned char)
                (((n >> (brow * 2)) & 1 ? 0xF0 : 0) |
                 ((n >> (brow * 2 + 1)) & 1 ? 0x0F : 0));
        }
}

#ifdef CPQ
/* Real Portable III: font is char-gen RAM, mapped into B800 by port 23C6h bit 3
 * (CALIB-verified; mirrors demo/textplayer.c). No VGA on the plasma. */
static void cpq_load_font(const unsigned char *glyphs)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    unsigned char old = (unsigned char) inp(0x23C6);
    int i;
    outp(0x23C6, (unsigned char)(old | 0x08));
    for (i = 0; i < 256 * 16; i++) v[i] = glyphs[i];
    outp(0x23C6, (unsigned char)(old & ~0x08));
}
/* Save the current char-gen RAM (the BIOS ROM text font) so we can restore it
 * when the host switches back to TEXT mode after a graphics/shaded frame loaded
 * the box font. Reading char-gen RAM via 23C6h bit 3 is the proven textplayer.c
 * path. Call ONCE at startup, right after set_mode(3) reloads the ROM font. */
static void cpq_save_font(unsigned char *dest)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    unsigned char old = (unsigned char) inp(0x23C6);
    int i;
    outp(0x23C6, (unsigned char)(old | 0x08));
    for (i = 0; i < 256 * 16; i++) dest[i] = v[i];
    outp(0x23C6, (unsigned char)(old & ~0x08));
}
#else
/* DOSBox/VGA: char-gen plane 2 at A000 + the BIOS path (large-model-safe). */
static void vga_load_font(const unsigned char *glyphs)
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xA000, 0x0000);
    int c, r;
    outp(0x3C4, 0x00); outp(0x3C5, 0x01);
    outp(0x3C4, 0x02); outp(0x3C5, 0x04);
    outp(0x3C4, 0x04); outp(0x3C5, 0x07);
    outp(0x3C4, 0x00); outp(0x3C5, 0x03);
    outp(0x3CE, 0x04); outp(0x3CF, 0x02);
    outp(0x3CE, 0x05); outp(0x3CF, 0x00);
    outp(0x3CE, 0x06); outp(0x3CF, 0x00);
    for (c = 0; c < 256; c++)
        for (r = 0; r < 16; r++) p[c * 32 + r] = glyphs[c * 16 + r];
    outp(0x3C4, 0x00); outp(0x3C5, 0x01);
    outp(0x3C4, 0x02); outp(0x3C5, 0x03);
    outp(0x3C4, 0x04); outp(0x3C5, 0x03);
    outp(0x3C4, 0x00); outp(0x3C5, 0x03);
    outp(0x3CE, 0x04); outp(0x3CF, 0x00);
    outp(0x3CE, 0x05); outp(0x3CF, 0x10);
    outp(0x3CE, 0x06); outp(0x3CF, 0x0E);
}
static void bios_restore_rom_font(void)
{
    union REGS r; r.x.ax = 0x1114; r.h.bl = 0x00; int86(0x10, &r, &r);
}
#endif

static void set_mode(unsigned m) { union REGS r; r.x.ax = m; int86(0x10, &r, &r); }
static void dots8(void) { outp(0x3C4, 0x01); outp(0x3C5, (unsigned char)(inp(0x3C5) | 0x01)); }
static void disable_blink(void)
{
    union REGS r; r.x.ax = 0x1003; r.x.bx = 0x0000; int86(0x10, &r, &r);
}

/* Compaq plasma half-intensity (port 23C6h bit 7) -- the per-cell amber lever.
 * Harmless no-op in DOSBox (unmapped port). State-tracked. */
static void set_half_intensity(int on)
{
    if (hi_state == on) return;
    outp(0x23C6, (unsigned char)((inp(0x23C6) & ~0xE0) | (on ? 0x80 : 0x00)));
    hi_state = on;
}

static void use_box_font(void)
{
    if (font_state == FONT_BOX) return;
#ifdef CPQ
    cpq_load_font(boxfont);
#else
    vga_load_font(boxfont);
#endif
    font_state = FONT_BOX;
}
static void use_rom_font(void)
{
    if (font_state == FONT_ROM) return;
#ifdef CPQ
    cpq_load_font(romfont);        /* restore saved BIOS font -> readable text */
#else
    bios_restore_rom_font();
#endif
    font_state = FONT_ROM;
}

/* 1-bit box page (2000 chars) -> B800, fixed bright attr 0x07. */
static void show_graphics(const unsigned char *page)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    unsigned i;
    for (i = 0; i < CELLS; i++) { v[i << 1] = page[i]; v[(i << 1) + 1] = 0x07; }
}
/* char+attr page (4000 bytes) -> B800 verbatim (shaded 'S' or real text 'T'). */
static void show_charattr(const unsigned char *page, unsigned bytes)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    unsigned i;
    if (bytes > TBYTES) bytes = TBYTES;
    for (i = 0; i < bytes; i++) v[i] = page[i];
}

static void render_frame(unsigned char kind, unsigned len)
{
    if (kind == KIND_G) {
        use_box_font(); set_half_intensity(0); show_graphics(netbuf);
    } else if (kind == KIND_S) {
        use_box_font(); set_half_intensity(1); show_charattr(netbuf, len);
    } else { /* KIND_T */
        use_rom_font(); set_half_intensity(0); show_charattr(netbuf, len);
    }
}

/* ===== audio (Sound Blaster) =============================================== */
#define HDR_LEN 12
#define HALF    2048u                      /* 0.256 s per half @ 8000 (0.5 s DMA).
                                            * Audio is UDP now (jitter ring in
                                            * mtcp_api); on starvation the DMA half is
                                            * SILENCE-filled, never stale-replayed, so
                                            * a small DMA ring is fine -- the jitter
                                            * ring absorbs the network, and small =
                                            * low latency + keeps DGROUP under 64K. */
#define BUFSZ   (HALF * 2u)

static unsigned sb_base = 0x220;
static unsigned sb_irq  = 5;
static unsigned sb_dma  = 1;

static const unsigned dma_addr[4] = {0x00, 0x02, 0x04, 0x06};
static const unsigned dma_cnt[4]  = {0x01, 0x03, 0x05, 0x07};
static const unsigned dma_page[4] = {0x87, 0x83, 0x81, 0x82};

static unsigned char dma_raw[BUFSZ * 2];
static unsigned char far *dbuf;
static unsigned long dbuf_phys;

static volatile int  half_free[2] = {0, 0};
static volatile long underruns    = 0;
static volatile long irqs         = 0;
static void (__interrupt __far *old_sb_isr)(void);

static void dsp_write(unsigned char v)
{
    while (inp(sb_base + 0x0C) & 0x80) { }
    outp(sb_base + 0x0C, v);
}
static int dsp_reset(void)
{
    int i, t;
    outp(sb_base + 0x06, 1);
    for (i = 0; i < 8; ++i) inp(sb_base + 0x06);
    outp(sb_base + 0x06, 0);
    for (t = 0; t < 4000; ++t)
        if ((inp(sb_base + 0x0E) & 0x80) && inp(sb_base + 0x0A) == 0xAA) return 0;
    return -1;
}
static void __interrupt __far sb_isr(void)
{
    int done = (int)(irqs & 1);
    inp(sb_base + 0x0E);
    if (half_free[done]) ++underruns;
    half_free[done] = 1;
    ++irqs;
    if (sb_irq >= 8) outp(0xA0, 0x20);
    outp(0x20, 0x20);
}
static void program_dma(void)
{
    unsigned off  = (unsigned)(dbuf_phys & 0xFFFF);
    unsigned page = (unsigned)((dbuf_phys >> 16) & 0xFF);
    unsigned cnt  = BUFSZ - 1;
    outp(0x0A, 0x04 | sb_dma);
    outp(0x0C, 0x00);
    outp(0x0B, 0x58 | sb_dma);
    outp(dma_addr[sb_dma], off & 0xFF);
    outp(dma_addr[sb_dma], (off >> 8) & 0xFF);
    outp(dma_cnt[sb_dma], cnt & 0xFF);
    outp(dma_cnt[sb_dma], (cnt >> 8) & 0xFF);
    outp(dma_page[sb_dma], page);
    outp(0x0A, sb_dma);
}
static void install_sb_irq(void)
{
    unsigned vec = (sb_irq < 8) ? (0x08 + sb_irq) : (0x70 + sb_irq - 8);
    old_sb_isr = _dos_getvect(vec);
    _dos_setvect(vec, sb_isr);
    if (sb_irq < 8) outp(0x21, inp(0x21) & ~(1 << sb_irq));
    else { outp(0xA1, inp(0xA1) & ~(1 << (sb_irq - 8))); outp(0x21, inp(0x21) & ~(1 << 2)); }
}
static void remove_sb_irq(void)
{
    unsigned vec = (sb_irq < 8) ? (0x08 + sb_irq) : (0x70 + sb_irq - 8);
    if (sb_irq < 8) outp(0x21, inp(0x21) | (1 << sb_irq));
    else            outp(0xA1, inp(0xA1) | (1 << (sb_irq - 8)));
    if (old_sb_isr) _dos_setvect(vec, old_sb_isr);
}
static void align_dma_buffer(void)
{
    unsigned long base = ((unsigned long)FP_SEG(dma_raw) << 4) + FP_OFF(dma_raw);
    unsigned long next64k = (base | 0xFFFFUL) + 1;
    unsigned long start = ((next64k - base) >= BUFSZ) ? base : next64k;
    dbuf_phys = start;
    dbuf = (unsigned char far *)MK_FP((unsigned)(start >> 4), (unsigned)(start & 0x0F));
}
static void parse_blaster(void)
{
    char *b = getenv("BLASTER"); char *p;
    if (!b) return;
    for (p = b; *p; ++p) {
        if (*p=='A'||*p=='a') sb_base = (unsigned)strtol(p+1, NULL, 16);
        else if (*p=='I'||*p=='i') sb_irq = (unsigned)atoi(p+1);
        else if (*p=='D'||*p=='d') sb_dma = (unsigned)atoi(p+1);
    }
}

/* ===== keyboard (INT 9 capture -> ring) ==================================== */
#define KBD_DATA_PORT 0x60
#define SC_SCROLLLOCK 0x46
#define E0_PREFIX     0xE0
#define FLAG_PRESSED  0x01
#define RING_BITS 7
#define RING_SIZE (1 << RING_BITS)
#define RING_MASK (RING_SIZE - 1)

static volatile unsigned char ring[RING_SIZE][2];
static volatile unsigned char ring_head = 0, ring_tail = 0;
static volatile unsigned long isr_dropped = 0;
static volatile unsigned char want_quit = 0;
static volatile unsigned char ext_pending = 0;
static volatile unsigned char ctrl_down = 0;   /* for the Compaq's Ctrl+ü = ESC combo */
static volatile unsigned char video_on = 1;   /* NUM LOCK toggles: off -> stop reading+
                                                  rendering video so the socket back-
                                                  pressures the host (bandwidth freed) and
                                                  the 286 stops burning cycles on renders */
static void (__interrupt __far *old_int9)(void);

static void ring_push(unsigned char k, unsigned char f)
{
    unsigned char nh = (unsigned char)((ring_head + 1) & RING_MASK);
    if (nh != ring_tail) {
        ring[ring_head][0] = k; ring[ring_head][1] = f; ring_head = nh;
    } else isr_dropped++;
}

static void __interrupt __far kbd_isr(void)
{
    unsigned char sc = (unsigned char) inp(KBD_DATA_PORT);
    if (sc == E0_PREFIX) {
        ext_pending = 1;
    } else {
        const unsigned char is_ext   = ext_pending;
        const unsigned char is_break = (unsigned char)(sc & 0x80);
        const unsigned char code     = (unsigned char)(sc & 0x7F);
        unsigned char kbd;
        if (ext_pending) { ext_pending = 0; kbd = kbd_ext[code]; }
        else             { kbd = kbd_main[code]; }
        if (!is_break && code == SC_SCROLLLOCK) want_quit = 1;
        if (!is_break && code == 0x45) video_on = (unsigned char)!video_on;  /* NUM LOCK */
        if (code == 0x1D) ctrl_down = (unsigned char)!is_break;   /* Ctrl make/break */
        if (!is_break && !is_ext && ctrl_down && code == 0x1A) {
            /* Compaq has no ESC key -- ESC is Ctrl+ü, and ü sits at the US '['
             * position (scancode 0x1A) on the German layout, i.e. Ctrl+[. DOOM/DOS
             * need the ESC SCANCODE, not Ctrl+[, so emit a clean ESC tap here. */
            ring_push(K_esc, FLAG_PRESSED);
            ring_push(K_esc, 0);
        } else if (kbd != K_NONE) {
            ring_push(kbd, is_break ? 0 : FLAG_PRESSED);
        }
    }
    /* SWALLOW the key: send EOI ourselves and do NOT chain to the BIOS INT 9.
     * We already read the scancode from port 0x60 above and forward it over the
     * net, so the local machine needs nothing more. Chaining would let BIOS pile
     * every key into its 16-byte type-ahead buffer, which we never drain (we're
     * busy rendering) -- it fills and BIOS beeps on every keystroke. Not chaining
     * = no buffer, no beep. (SCROLL/NUM LOCK are handled directly above.) */
    outp(0x20, 0x20);
}
static void hook_int9(void)   { old_int9 = _dos_getvect(0x09); _dos_setvect(0x09, kbd_isr); }
static void unhook_int9(void) { if (old_int9) _dos_setvect(0x09, old_int9); }

/* ===== startup helpers ===================================================== */
static int keyhit(void)
{
    unsigned far *h = (unsigned far *)MK_FP(0x40, 0x1A);
    unsigned far *t = (unsigned far *)MK_FP(0x40, 0x1C);
    return *h != *t;
}
static unsigned getkey(void) { union REGS r; r.h.ah = 0; int86(0x16, &r, &r); return r.x.ax; }
#define K_ESC 0x1B

/* Blocking read of exactly n bytes from handle (startup only: greetings +
 * audio prefill). Pumps mtcp_drain so ALL sockets stay alive; ESC aborts.
 * 0 ok, -1 disconnect, 1 ESC. */
static int recv_n(int h, unsigned char far *dst, unsigned n)
{
    unsigned got = 0;
    while (got < n) {
        int r;
        mtcp_drain();
        r = mtcp_recv_h(h, dst + got, (unsigned short)(n - got));
        if (r < 0) return -1;
        if (r > 0) got += (unsigned)r;
        else if (keyhit() && (getkey() & 0xFF) == K_ESC) return 1;
    }
    return 0;
}

int main(int argc, char **argv)
{
    const char *host = (argc > 1) ? argv[1] : "10.0.2.2";
    unsigned short vport = (unsigned short)((argc > 2) ? atoi(argv[2]) : 6403);
    unsigned short aport = (unsigned short)((argc > 3) ? atoi(argv[3]) : 6404);
    unsigned short kport = (unsigned short)((argc > 4) ? atoi(argv[4]) : 6402);
    int kh;                                    /* keys = TCP; video+audio = UDP     */
    unsigned char greet[HDR_LEN];
    unsigned long rate = 8000;                 /* UDP audio has no header; fixed fmt */
    unsigned char tc;
    int audio_ok = 1, keys_ok = 1;
    unsigned long last_hello = 0;              /* UDP subscribe keepalive timer     */
    int fill_half = 0; unsigned fill_pos = 0;
    int aud_primed = 0;                        /* UDP audio: cushion built before play */
    unsigned long run_secs = 0, frames = 0, passes = 0;   /* SECS=N run-limit + stats */
    unsigned long t0, deadline = 0, elapsed = 0, fps10;
    unsigned long udp_frags = 0, udp_done = 0;            /* DIAG: UDP rx counters    */
    unsigned long audio_bytes = 0, audio_gap = 0;         /* DIAG: audio rx / silence */

    /* launch flags (keywords, so numeric ports still parse): NOAUD = no audio leg
     * (BOXALL becomes ~BOXVIEW -> isolates whether audio drags video); NOVID = no
     * video (isolate audio). Keyboard-free, for diagnosing the combined slowdown. */
    { int i; for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "NOAUD") == 0) audio_ok = 0;
        if (strcmp(argv[i], "NOVID") == 0) video_on = 0;
        if (strncmp(argv[i], "SECS=", 5) == 0) run_secs = (unsigned long) atol(argv[i] + 5);
    } }

    printf("BOXALL - unified video+audio+keys thin client%s%s\r\n",
           audio_ok ? "" : " [NOAUD]", video_on ? "" : " [NOVID]");
    parse_blaster();
    printf("SB at A%03X IRQ %u DMA %u\r\n", sb_base, sb_irq, sb_dma);

    build_box_font();

    printf("mTCP init... ");
    if (mtcp_init() != 0) { printf("FAILED (packet driver / MTCPCFG?)\r\n"); return 1; }
    printf("ok\r\n");

    /* --- open sockets: keys are TCP (tiny, must be reliable); video AND audio
     * are UDP now (loss-tolerant -- a marginal link can't deadlock TCP flow
     * control or back up the host FIFO; see concepts/udp-video-leg.md). Keys TCP
     * first so ARP is warm before the UDP hellos. */
    printf("connect keys  %s:%u ... ", host, kport);
    kh = mtcp_open(host, kport, 512);                 /* keys = NON-FATAL: flakiest     */
    if (kh < 0) { printf("unavailable -- running without keys\r\n"); keys_ok = 0; }
    else printf("ok\r\n");

    /* VIDEO + AUDIO over UDP: register receivers, then subscribe with a few
     * keepalives. UDP is connectionless -- no greeting; the host streams on our
     * first hello. Audio format is fixed (8000 Hz 8-bit mono = the conf). */
    printf("subscribe video (UDP) %s:%u ... ", host, vport);
    if (mtcp_udp_open(vport) != 0) {
        printf("FAILED\r\n"); if (keys_ok) mtcp_close_h(kh); mtcp_shutdown(); return 2; }
    printf("ok\r\nsubscribe audio (UDP) %s:%u ... ", host, aport);
    if (audio_ok && mtcp_audio_open(aport) != 0) {
        printf("unavailable -- running without audio\r\n"); audio_ok = 0; }
    else printf("ok\r\n");
    { int i; for (i = 0; i < 5; i++) {
        mtcp_udp_hello(host, vport);
        if (audio_ok) mtcp_audio_hello(host, aport);
        mtcp_drain(); } }

    /* --- keys greeting BXK1 (video + audio are UDP, no greeting) --- */
    if (keys_ok && (recv_n(kh, (unsigned char far *)greet, 4) != 0 ||
        greet[0]!='B'||greet[1]!='X'||greet[2]!='K'||greet[3]!='1')) {
        printf("keys greeting failed -- running without keys\r\n"); keys_ok = 0; }
    printf("streams up: video, audio %lu Hz (UDP), keys=%s\r\n", rate, keys_ok ? "on" : "off");

    /* --- audio: detect SB, start DMA playback (skipped entirely if NOAUD) --- */
    if (audio_ok) {
    if (dsp_reset() != 0) { printf("Sound Blaster not found at A%03X.\r\n", sb_base); goto fail; }
    align_dma_buffer();
    _fmemset(dbuf, 0x80, BUFSZ);              /* both halves = silence to start    */
    /* NO blocking pre-fill: start the DMA on the silence buffer and let the loop fill
     * it as audio arrives (a blocking pre-fill stalls the whole client on real WiFi). */
    half_free[0] = half_free[1] = 0; irqs = 0;
    install_sb_irq();
    program_dma();
    tc = (unsigned char)(256u - (1000000UL / rate));
    dsp_write(0xD1);                         /* speaker on            */
    dsp_write(0x40); dsp_write(tc);          /* sample rate (T const) */
    dsp_write(0x48);                         /* set block size        */
    dsp_write((HALF - 1) & 0xFF); dsp_write((HALF - 1) >> 8);
    dsp_write(0x1C);                         /* 8-bit auto-init play   */
    }

    /* --- screen to text mode + hook the keyboard, then run --- */
    set_mode(0x0003); dots8(); disable_blink(); font_state = FONT_ROM;
#ifdef CPQ
    cpq_save_font(romfont);   /* capture the BIOS text font NOW (set_mode reloaded
                               * it) so TEXT frames stay readable after the box font
                               * is loaded for a graphics/shaded frame. */
#endif
    hook_int9();

    /* ===== cooperative main loop: all three legs, all non-blocking ===== */
    t0 = BIOS_TICK;
    if (run_secs) deadline = t0 + run_secs * 18UL + (run_secs * 2UL) / 10UL; /* 18.2/s */
    for (;;) {
        passes++;
        if (deadline && BIOS_TICK >= deadline) break;    /* SECS= run-limit (my stop) */
        mtcp_drain();

        /* AUDIO (UDP jitter ring): fill each freed DMA half with a WHOLE half of
         * real PCM (never a partial half padded with drifting silence). A small
         * cushion (PRIME) is built first so brief network jitter doesn't starve us;
         * if the ring runs dry we SILENCE-fill (a gap, not the old frozen loop) and
         * re-prime. The host paces audio at 8000 B/s; the ring tracks it. */
        if (audio_ok && half_free[fill_half]) {
            int av = mtcp_audio_avail();
            if (!aud_primed) {                       /* build cushion: play silence */
                _fmemset(dbuf + (unsigned)fill_half * HALF, 0x80, HALF);
                half_free[fill_half] = 0; fill_half ^= 1;
                if (av >= (int)(2u * HALF)) aud_primed = 1;
            } else if (av >= (int)HALF) {            /* have a half of real audio   */
                mtcp_audio_read(dbuf + (unsigned)fill_half * HALF, (unsigned short)HALF);
                half_free[fill_half] = 0; fill_half ^= 1;
            } else {                                 /* starved -> gap + re-prime    */
                _fmemset(dbuf + (unsigned)fill_half * HALF, 0x80, HALF);
                half_free[fill_half] = 0; fill_half ^= 1;
                aud_primed = 0;
            }
        }

        /* VIDEO (UDP): the BXVU handler reassembles whole frames inside
         * mtcp_drain() above; here we just render the latest COMPLETE one. UDP
         * has no flow-control window, so a frame the 286 can't keep up with is
         * simply dropped -- it can never deadlock the stream. NUM LOCK off
         * (video_on=0) -> just discard ready frames (frees the 286 for audio). */
        {
            unsigned vlen; unsigned char vkind;
            if (mtcp_udp_poll(netbuf, &vlen, &vkind)) {
                if (video_on && vlen <= TBYTES) { render_frame(vkind, vlen); frames++; }
            }
        }
        /* Re-subscribe video + audio ~1x/sec so the host keeps streaming to us
         * (and recovers across a host bounce / brief drop). */
        if (BIOS_TICK - last_hello >= 18UL) {
            mtcp_udp_hello(host, vport);
            if (audio_ok) mtcp_audio_hello(host, aport);
            last_hello = BIOS_TICK;
        }

        /* KEYS: one queued make/break per pass (non-fatal on error). */
        if (keys_ok && ring_tail != ring_head) {
            unsigned char ev[2];
            ev[0] = ring[ring_tail][0]; ev[1] = ring[ring_tail][1];
            ring_tail = (unsigned char)((ring_tail + 1) & RING_MASK);
            if (mtcp_send_h(kh, ev, 2) < 0) keys_ok = 0;
        }

        if (want_quit) break;                        /* SCROLL LOCK           */
    }

    /* Capture elapsed at the loop exit -- BEFORE teardown, since a stalled TCP
     * close() can block for many seconds and would otherwise inflate the stat. */
    elapsed = BIOS_TICK - t0;                              /* ticks @ 18.2 Hz */

    /* --- teardown (order matters: ISRs off before closing the stack) --- */
    unhook_int9();
    dsp_write(0xDA); dsp_reset(); dsp_write(0xD3);   /* stop DMA + DAC + spk  */
    remove_sb_irq();
    set_half_intensity(0); use_rom_font(); set_mode(0x0003);
    { unsigned long fr = 0, fc = 0;
      mtcp_udp_diag(&fr, &fc); udp_frags = fr; udp_done = fc;
      mtcp_audio_diag(&audio_bytes, &audio_gap); }
    mtcp_udp_close(vport); if (audio_ok) mtcp_audio_close(aport); mtcp_close_h(kh);
    mtcp_shutdown();
    fps10 = elapsed ? (frames * 182UL) / elapsed : 0;      /* fps x10 */
    printf("BOXALL STATS: %lu frames in %lu.%lu s = %lu.%lu fps | loop passes %lu | "
           "audio underruns %ld irqs %ld rx %lu silence %lu (%lu B/s) | key-drops %lu | "
           "udp frags-rx %lu reasm %lu | mode %s%s\r\n",
           frames, elapsed * 10UL / 182UL, (elapsed * 100UL / 182UL) % 10UL,
           fps10 / 10UL, fps10 % 10UL, passes, underruns, irqs, audio_bytes, audio_gap,
           elapsed ? (audio_bytes * 182UL / (elapsed * 10UL)) : 0UL, isr_dropped,
           udp_frags, udp_done, video_on ? "V" : "-", audio_ok ? "A" : "-");
    return 0;

fail:
    mtcp_udp_close(vport); if (audio_ok) mtcp_audio_close(aport); mtcp_close_h(kh);
    mtcp_shutdown();
    return 3;
}
