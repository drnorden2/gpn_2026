/* BOXVIEW.EXE -- DOS box-page streaming CLIENT (the receiver half), UNIFIED.
 *
 * Mode-aware receiver for the BXV2 typed-frame protocol (see
 * ../boxstream/box_proto.h). It stays in 80x25 TEXT mode the whole time and
 * renders EVERYTHING to B800 -- the same "unified B800 + font-RAM" model the
 * real Compaq Portable III uses (demo/textplayer.c). There is no VGA mode 13h
 * here any more; the Portable III has no VGA.
 *
 *   greeting  : 4-byte "BXV2" on connect.
 *   G frame   : 2000-byte box page. We ensure the BOX-GLYPH font is loaded
 *               (glyph N == box pattern N, byte-identical to the encoder LUT and
 *               to textplayer.c/build_font), then write the 2000 char bytes
 *               straight to B800 -- "downsampled graphics driven by the
 *               character conversion".
 *   T frame   : 4000-byte char+attr page. We ensure the NORMAL ROM 8x16 font is
 *               restored, then write the 4000 bytes to B800 -- readable text in
 *               the real font, colours and box-drawing chars intact.
 *   S frame   : 4000-byte char+attr page where the CHAR byte is a box pattern
 *               (BOX font, like G) and the ATTR byte carries a per-cell amber
 *               LEVEL. We load the box font AND switch the plasma to HALF-
 *               INTENSITY mode (port 23C6h bit 7) so the attribute intensity bit
 *               selects dim/normal/bright per cell, then write the 4000 bytes to
 *               B800. This is the real-hardware shaded path (demo/textplayer.c
 *               setup_display 23C6h + show_full per-cell attr) -- the ONLY way to
 *               see the plasma's multi-level amber, which no emulator can model.
 *
 * The graphics->text transition RESTORES the character table (the core rule) so
 * text is never box-glyph garbage. We track which font is loaded and only swap
 * on an actual transition (no per-frame thrash).
 *
 * THE -ml LANDMINE (README gotcha) is beaten two ways:
 *   1. The font buffer's REAL far address is passed to INT 10h AX=1110h as
 *      ES:BP via FP_SEG/FP_OFF (large model makes `font` a far object; a
 *      near/DS-relative BP is what came up blank before). This mirrors
 *      textplayer.c's load_font(FP_SEG(fp), FP_OFF(fp)).
 *   2. The font is ALSO uploaded by a direct VGA font-plane write (plane 2 via
 *      the sequencer + graphics controller map-mask -- the exact technique the
 *      BIOS itself uses). This needs no BIOS buffer pointer at all, so it is
 *      immune to any large-model ES:BP subtlety. We do (2) as the load path and
 *      keep (1) available; the ROM font is restored with INT 10h AX=1114h.
 *
 * Build:  ./build.sh   (OpenWatcom in Docker; links the mTCP library)
 * Run:    BOXVIEW <host> <port>     (defaults 10.0.2.2 6400 = DOSBox slirp host)
 *         needs a packet driver loaded + MTCPCFG set (see boxstream-recv.conf).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <i86.h>

#include "mtcp_api.h"

/* -DBVLOG builds an instrumented receiver that appends, on every G<->T font
 * transition, the new kind + current font_state + a 16-byte sample of B800 char
 * codes to BVLOG.TXT. This is the deterministic receiver-side proof of the font
 * lifecycle (box-glyphs on graphics, ROM font restored on graphics->text). The
 * normal build omits it entirely (lean). */
#ifdef BVLOG
#include <fcntl.h>
#include <io.h>
#endif

#define COLS   80
#define ROWS   25
#define CELLS  (COLS * ROWS)            /* 2000 = one box page / char-only T  */
#define TBYTES (CELLS * 2)              /* 4000 = char+attr text page         */
#define TSEG   0xB800                   /* colour text page segment           */
#define GREETLEN 4
#define HDRLEN   4                      /* [type][kind][len-lo][len-hi]       */
#define KIND_G   'G'
#define KIND_T   'T'
#define KIND_S   'S'                    /* shaded: box pattern + per-cell amber */

static unsigned char boxfont[256 * 16]; /* box glyphs == the encoder LUT      */
static unsigned char netbuf[TBYTES];    /* one frame payload (G=2000, T=4000) */

/* ---- font lifecycle ---------------------------------------------------- */
/* Which font table is live in the character generator right now. */
enum { FONT_NONE = 0, FONT_BOX, FONT_ROM };
static int font_state = FONT_NONE;

/* build_font: glyph N's 8x16 bitmap encodes box pattern N exactly as
 * demo/textplayer.c build_font (and box_encode.h): a cell is 2 wide x 4 tall;
 * each of the 4 box-rows spans 4 scanlines; bit b set -> that half is solid. */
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

/* Direct VGA font upload: write 256 glyphs x 16 rows into character-generator
 * plane 2 at A000:0000. This is the mechanism the BIOS INT 10h AX=1110h uses
 * internally; doing it by hand needs NO BIOS far buffer pointer, so it is
 * immune to the large-model ES:BP blank-screen landmine. Sequence per the
 * standard VGA "load font into plane 2" procedure:
 *   Sequencer: sync reset, map mask=plane2, sequential addressing, memory on.
 *   Graphics ctrl: read map=2, no odd/even, map A000 64K window.
 *   Write 32 bytes/char (16 used) at A000 + char*32. Then restore text regs. */
static void vga_load_font(const unsigned char *glyphs)
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xA000, 0x0000);
    int c, r;

    /* --- map the font plane in --- */
    outp(0x3C4, 0x00); outp(0x3C5, 0x01);  /* SEQ: synchronous reset        */
    outp(0x3C4, 0x02); outp(0x3C5, 0x04);  /* SEQ map mask = plane 2        */
    outp(0x3C4, 0x04); outp(0x3C5, 0x07);  /* SEQ mem mode: seq, ext mem    */
    outp(0x3C4, 0x00); outp(0x3C5, 0x03);  /* SEQ: end reset                */
    outp(0x3CE, 0x04); outp(0x3CF, 0x02);  /* GC read map select = plane 2  */
    outp(0x3CE, 0x05); outp(0x3CF, 0x00);  /* GC mode: no odd/even          */
    outp(0x3CE, 0x06); outp(0x3CF, 0x00);  /* GC misc: A000 128K, no o/e    */

    for (c = 0; c < 256; c++)
        for (r = 0; r < 16; r++)
            p[c * 32 + r] = glyphs[c * 16 + r];

    /* --- restore normal text addressing --- */
    outp(0x3C4, 0x00); outp(0x3C5, 0x01);
    outp(0x3C4, 0x02); outp(0x3C5, 0x03);  /* SEQ map mask = planes 0,1     */
    outp(0x3C4, 0x04); outp(0x3C5, 0x03);  /* SEQ mem mode: odd/even        */
    outp(0x3C4, 0x00); outp(0x3C5, 0x03);
    outp(0x3CE, 0x04); outp(0x3CF, 0x00);  /* GC read map = plane 0         */
    outp(0x3CE, 0x05); outp(0x3CF, 0x10);  /* GC mode: odd/even on          */
    outp(0x3CE, 0x06); outp(0x3CF, 0x0E);  /* GC misc: B800 32K, o/e        */
}

/* INT 10h AX=1110h user 8x16 font upload, block 0, ES:BP=font, CX=256, BH=16.
 * ES:BP is the buffer's REAL far address (passed seg in AX, off in DX) -- the
 * large-model-correct form (textplayer.c). Kept as a belt-and-braces second
 * path; vga_load_font is the primary mechanism. */
void bios_load_font(unsigned seg, unsigned off);
#pragma aux bios_load_font =     \
    "push bp"                    \
    "mov  es, ax"                \
    "mov  bp, dx"                \
    "mov  ax, 1110h"             \
    "mov  bx, 1000h"             \
    "mov  cx, 256"               \
    "xor  dx, dx"                \
    "int  10h"                   \
    "pop  bp"                    \
    parm [ax] [dx]               \
    modify [ax bx cx dx es];

/* INT 10h AX=1114h: restore the ROM 8x16 font (block 0). Pure BIOS, no buffer. */
static void bios_restore_rom_font(void)
{
    union REGS r;
    r.x.ax = 0x1114;            /* load ROM 8x16 font */
    r.h.bl = 0x00;             /* block 0 */
    int86(0x10, &r, &r);
}

#ifdef CPQ
/* Real Portable III: the font is char-gen RAM, mapped into B800 by port 23C6h bit 3
 * (seasip/John Elliott; verified on hardware via demo/calib.c -> CALIB.EXE). There is
 * NO VGA plane-2 / INT 10h font path on the plasma, so the DOSBox upload below does
 * nothing here -- we reprogram the glyphs directly. Mirrors demo/textplayer.c font_io.
 * NB: this writes 256x16 bytes to B800 while bit 3 maps char-gen RAM in; doing it in
 * DOSBox (where bit 3 is ignored and B800 is the visible text page) would CORRUPT the
 * screen -- which is exactly why it is #ifdef CPQ (build the Compaq binary with
 * BOXVIEW_DEFS=-dCPQ; the default build keeps the DOSBox VGA path). */
static void cpq_load_font(const unsigned char *glyphs)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    unsigned char old = (unsigned char) inp(0x23C6);
    int i;
    outp(0x23C6, (unsigned char)(old | 0x08));   /* map char-gen RAM into B800 */
    for (i = 0; i < 256 * 16; i++)
        v[i] = glyphs[i];
    outp(0x23C6, (unsigned char)(old & ~0x08));  /* back to text display (B800 = chars) */
}
#endif

/* Load the box-glyph font (only when not already live). */
static void use_box_font(void)
{
    if (font_state == FONT_BOX)
        return;
#ifdef CPQ
    /* Portable III char-gen RAM via 23C6h bit 3 (the only path that works on glass). */
    cpq_load_font(boxfont);
#else
    /* DOSBox/VGA: deterministic direct-plane upload (large-model safe)... */
    vga_load_font(boxfont);
    /* ...plus the BIOS path with a correct ES:BP so BIOS font_tables[] tracks it. */
    { unsigned char far *fp = (unsigned char far *) boxfont;
      bios_load_font(FP_SEG(fp), FP_OFF(fp)); }
#endif
    font_state = FONT_BOX;
}

/* Restore the normal ROM font (only when box glyphs were live). */
static void use_rom_font(void)
{
    if (font_state == FONT_ROM)
        return;
    bios_restore_rom_font();
    font_state = FONT_ROM;
}

#ifdef BVLOG
/* Append one transition record to BVLOG.TXT: kind, font_state, and the first
 * 16 B800 char codes (hex) so an external reader can confirm box-pattern codes
 * vs real ASCII. Reading B800 here reflects whatever the *previous* frames left;
 * we call it right AFTER rendering the first frame of a new kind. */
static void bvlog(char kind)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    FILE *f = fopen("BVLOG.TXT", "a");
    int i;
    if (!f) return;
    fprintf(f, "kind=%c font=%s b800=", kind,
            font_state == FONT_BOX ? "BOX" : font_state == FONT_ROM ? "ROM" : "NONE");
    for (i = 0; i < 16; i++) fprintf(f, "%02X ", v[i << 1]);
    fprintf(f, "\r\n");
    fclose(f);
}
#endif

/* ---- display ----------------------------------------------------------- */
static void set_mode(unsigned m) { union REGS r; r.x.ax = m; int86(0x10, &r, &r); }

/* 8-dot character clock -> 80 cells * 8 == 640 wide, no 9th-column gap. The
 * Portable III is natively 8-dot; this matches it and removes the DOSBox-only
 * gap when box glyphs are shown. */
static void dots8(void)
{
    outp(0x3C4, 0x01);
    outp(0x3C5, (unsigned char)(inp(0x3C5) | 0x01));
}

static void disable_blink(void)   /* free attribute bit 7 so attr=box code ok */
{
    union REGS r;
    r.x.ax = 0x1003; r.x.bx = 0x0000;
    int86(0x10, &r, &r);
}

/* Compaq plasma HALF-INTENSITY mode via port 23C6h bits 5-7 (0x80) -- the per-cell
 * shading lever. In this mode the attribute intensity bit selects dim vs normal,
 * giving normal/dim/off + bright per cell (demo/textplayer.c setup_display). Only
 * meaningful on the real Portable III; on a plain VGA/DOSBox the port is unmapped
 * so this is harmless (and the box glyphs still show CGA grey levels from the attr,
 * a usable emulator preview). State-tracked so we only poke it on a transition. */
static int hi_state = -1;          /* -1 unknown, 0 off, 1 half-intensity */
static void set_half_intensity(int on)
{
    if (hi_state == on) return;
    outp(0x23C6, (unsigned char)((inp(0x23C6) & ~0xE0) | (on ? 0x80 : 0x00)));
    hi_state = on;
}

/* Box page (2000 char bytes) -> B800, attribute 0x07 (grey on black). The box
 * glyph is in the char cell; a fixed bright attribute lights it. */
static void show_graphics(const unsigned char *page)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    unsigned i;
    for (i = 0; i < CELLS; i++) {
        v[i << 1]       = page[i];
        v[(i << 1) + 1] = 0x07;
    }
}

/* Char+attr text page (4000 bytes char,attr,...) -> B800 verbatim: the real
 * characters in the real ROM font, original colours preserved. */
static void show_text(const unsigned char *page, unsigned bytes)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    unsigned i;
    if (bytes > TBYTES) bytes = TBYTES;
    for (i = 0; i < bytes; i++) v[i] = page[i];
}

/* ---- input ------------------------------------------------------------- */
static int keyhit(void)
{
    unsigned far *h = (unsigned far *) MK_FP(0x40, 0x1A);
    unsigned far *t = (unsigned far *) MK_FP(0x40, 0x1C);
    return *h != *t;
}
static unsigned getkey(void) { union REGS r; r.h.ah = 0; int86(0x16, &r, &r); return r.x.ax; }
#define K_ESC 0x1B

/* ---- framed receive ---------------------------------------------------- */
/* Blocking read of exactly n bytes into buf (pumps mTCP). Returns 0 ok, <0 on
 * disconnect, 1 if ESC was pressed (caller quits). */
static int recv_exact(unsigned char *buf, unsigned n)
{
    unsigned got = 0;
    while (got < n) {
        int r;
        mtcp_drain();
        r = mtcp_recv(buf + got, (unsigned short)(n - got));
        if (r < 0) return -1;
        if (r > 0) { got += (unsigned) r; continue; }
        if (keyhit() && (getkey() & 0xFF) == K_ESC) return 1;
    }
    return 0;
}

int main(int argc, char **argv)
{
    const char *host = (argc > 1) ? argv[1] : "10.0.2.2";
    unsigned short port = (unsigned short)((argc > 2) ? atoi(argv[2]) : 6400);
    unsigned char greet[GREETLEN];
    long gframes = 0, tframes = 0, sframes = 0;
    int rc;

    build_box_font();

    printf("BOXVIEW - unified B800 box-page/text receiver (BXV2)\r\n");
    printf("mTCP init... ");
    if (mtcp_init() != 0) { printf("FAILED (packet driver / MTCPCFG?)\r\n"); return 1; }
    printf("ok\r\nconnecting to %s:%u ... ", host, port);
    if (mtcp_connect(host, port) != 0) {
        printf("FAILED (is the boxstream server up?)\r\n");
        mtcp_shutdown();
        return 2;
    }
    printf("connected.\r\n");

    /* Greeting must be exactly "BXV2" -- fail hard otherwise (no guessing). */
    rc = recv_exact(greet, GREETLEN);
    if (rc != 0) { mtcp_close(); mtcp_shutdown();
                   printf("no greeting (%s)\r\n", rc < 0 ? "disconnect" : "ESC");
                   return 3; }
    if (greet[0] != 'B' || greet[1] != 'X' || greet[2] != 'V' || greet[3] != '2') {
        mtcp_close(); mtcp_shutdown();
        printf("bad greeting %02X%02X%02X%02X (expected BXV2)\r\n",
               greet[0], greet[1], greet[2], greet[3]);
        return 4;
    }

    /* Stay in 80x25 text mode for the whole session; start with the ROM font. */
    set_mode(0x0003);
    dots8();
    disable_blink();
    font_state = FONT_ROM;   /* mode 3 reset loaded the ROM font */

    printf("BXV2 ok. streaming (ESC to quit).\r\n");

    /* Receive loop: header then payload; render by kind; swap font on a real
     * G<->T transition only. */
    {
#ifdef BVLOG
    unsigned char prev_kind = 0;
#endif
    for (;;) {
        unsigned char hdr[HDRLEN];
        unsigned len;
        unsigned char kind;

        rc = recv_exact(hdr, HDRLEN);
        if (rc != 0) break;                 /* disconnect or ESC */
        kind = hdr[1];
        len  = (unsigned) hdr[2] | ((unsigned) hdr[3] << 8);
        if (len > TBYTES) break;            /* protocol violation: bail hard */

        rc = recv_exact(netbuf, len);
        if (rc != 0) break;

        if (kind == KIND_G) {
            use_box_font();                 /* glyphs <- box patterns (once)  */
            set_half_intensity(0);          /* 1-bit: fixed attr, normal mode */
            show_graphics(netbuf);
            gframes++;
        } else if (kind == KIND_S) {
            use_box_font();                 /* box glyphs, like G             */
            set_half_intensity(1);          /* attr intensity -> dim/normal   */
            show_text(netbuf, len);         /* char+attr verbatim (box+amber) */
            sframes++;
        } else if (kind == KIND_T) {
            use_rom_font();                 /* RESTORE ROM font on G/S->T     */
            set_half_intensity(0);          /* real text colours, normal mode */
            show_text(netbuf, len);
            tframes++;
        } else {
            break;                          /* unknown kind: fail hard        */
        }
#ifdef BVLOG
        if (kind != prev_kind) { bvlog((char) kind); prev_kind = kind; }
#endif
    }
    }

    mtcp_close();
    mtcp_shutdown();
    set_half_intensity(0);                  /* restore normal plasma mode     */
    use_rom_font();                         /* leave a readable prompt        */
    set_mode(0x0003);
    printf("BOXVIEW stopped: %ld graphics, %ld shaded, %ld text frames.\r\n",
           gframes, sframes, tframes);
    return 0;
}
