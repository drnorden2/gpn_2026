/* halfplay.c -- 128-glyph + inversion player for .CAP movies (PXM1, 4000 B/frame)
 *
 * The box font uses only character codes 128..255.  Codes 0..127 are the
 * untouched ROM ASCII font, so caption text (real letters) and box-graphics
 * coexist in one frame without any extra mechanism.
 *
 * Encoding invariant: for box pattern p in 0..255
 *   char = 128 + min(p, 255-p)     (always codes 128..255)
 *   attr = 0x07 if p < 128          (amber glyph on black)
 *   attr = 0x70 if p >= 128         (black glyph on amber bg = full complement)
 * Caption cells: char 0..127, attr 0x07
 *
 * Build (DOSBox/VGA):   wcc -2 -ox -ms -zq -bt=dos halfplay.c
 *                       wlink system dos name build/HALFPLAY.EXE file build/halfplay.obj
 * Build (real Compaq):  add -dCPQ to wcc; font goes through 23C6h char-gen RAM.
 */
#include <dos.h>
#include <conio.h>
#include <stdio.h>
#include <string.h>

#define TSEG   0xB800u
#define PAGESZ 0x1000u
#define COLS   80
#define ROWS   25
#define CELLS  (COLS * ROWS)   /* 2000 cells */
#define FBYTES (CELLS * 2)     /* 4000 bytes per frame: char+attr interleaved */
#define PACE   3               /* vsyncs to hold each frame (~20 fps at 60 Hz) */

static unsigned char hfont[128 * 16];
static unsigned char frame[FBYTES];

/* Build 128 box glyphs: glyph c encodes pattern c (bit k -> 4x4 sub-pixel block).
 * Stored at index c (0..127); uploaded to char codes 128..255 via load_hfont(). */
static void build_hfont(void)
{
    int c, r, brow;
    for (c = 0; c < 128; c++)
        for (r = 0; r < 16; r++) {
            brow = r >> 2;
            hfont[c * 16 + r] = (unsigned char)
                (((c >> (brow * 2))     & 1 ? 0xF0 : 0) |
                 ((c >> (brow * 2 + 1)) & 1 ? 0x0F : 0));
        }
}

/* INT 10h AX=1110h: load 128 user glyphs into char codes 128..255 (DX=128 char offset).
 * Codes 0..127 keep the ROM font -> ASCII captions stay readable without font swaps. */
void load_hfont(unsigned seg, unsigned off);
#pragma aux load_hfont =     \
    "push bp"                \
    "mov  es, ax"            \
    "mov  bp, dx"            \
    "mov  ax, 1110h"         \
    "mov  bx, 1000h"         \
    "mov  cx, 128"           \
    "mov  dx, 128"           \
    "int  10h"               \
    "pop  bp"                \
    parm [ax] [dx]           \
    modify [ax bx cx dx es];

static void set_mode(unsigned m) { union REGS r; r.x.ax = m; int86(0x10, &r, &r); }
static void set_page(unsigned p) { union REGS r; r.h.ah = 5; r.h.al = (unsigned char)p; int86(0x10, &r, &r); }

static void dots8(void)   /* 8-dot wide chars -> 640px, gap-free cells */
{
    outp(0x3C4, 0x01);
    outp(0x3C5, inp(0x3C5) | 0x01);
}

static void disable_blink(void)   /* attr bit 7 = bright bg, not blink */
{
    union REGS r; r.x.ax = 0x1003; r.x.bx = 0x0000; int86(0x10, &r, &r);
}

/* Remap VGA DAC so CGA colour 7 (grey in standard CGA) displays as amber.
 * This makes both attr 0x07 (amber fg on black) and attr 0x70 (black on amber bg)
 * show the correct plasma look in DOSBox/VGA.  On the real Compaq the panel is
 * amber by nature -- this call is harmless but unnecessary there. */
static void set_amber_palette(void)
{
    /* Colour 7 = full amber  (attr 0x07 fg / 0x70 bg) */
    outp(0x3C8, 7);
    outp(0x3C9, 63); outp(0x3C9, 43); outp(0x3C9, 0);
    /* Dim amber: on plasma colour 8 = half-intensity (fg nibble bit 3 set in 23C6h=4).
     * DOSBox hard-codes DAC[8] as grey, so redirect ATC palette register 8 -> DAC 48
     * and set DAC 48 = dim amber (~50%).  Applies to both attr 0x08 (fg=8) and
     * attr 0x80 (bg=8 when blink is disabled), giving dim amber fg and bg. */
    outp(0x3C8, 48);
    outp(0x3C9, 32); outp(0x3C9, 22); outp(0x3C9, 0);
    inp(0x3DA);               /* reset ATC flip-flop */
    outp(0x3C0, 0x08);        /* ATC palette register 8 ... */
    outp(0x3C0, 48);          /* ... points to DAC 48 = dim amber */
    inp(0x3DA);
    outp(0x3C0, 0x20);        /* re-enable display output */
}

static void set_start(unsigned page)   /* direct CRTC flip (page 0 or 1) */
{
    unsigned w = page * (PAGESZ >> 1);
    outp(0x3D4, 0x0C); outp(0x3D5, (unsigned char)(w >> 8));
    outp(0x3D4, 0x0D); outp(0x3D5, (unsigned char)(w & 0xFF));
}

static void vsync(void)
{
    while ( inp(0x3DA) & 0x08) ;
    while (!( inp(0x3DA) & 0x08)) ;
}

static void blit(unsigned page)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, page * PAGESZ);
    unsigned i;
    for (i = 0; i < FBYTES; i++) v[i] = frame[i];
}

static int keyhit(void)
{
    unsigned far *h = (unsigned far *) MK_FP(0x40, 0x1A);
    unsigned far *t = (unsigned far *) MK_FP(0x40, 0x1C);
    return *h != *t;
}

static unsigned getkey(void) { union REGS r; r.h.ah = 0; int86(0x16, &r, &r); return r.x.ax; }

#ifdef CPQ
static unsigned char saved_font[256 * 16];
static void font_io(unsigned char *buf, int wr)
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xB800, 0x0000);
    unsigned char v = (unsigned char) inp(0x23C6);
    int i;
    outp(0x23C6, v | 0x08);
    for (i = 0; i < 256 * 16; i++) { if (wr) p[i] = buf[i]; else buf[i] = p[i]; }
    outp(0x23C6, v);
}
static void cpq_tick(void)
{
    volatile unsigned long far *t = (volatile unsigned long far *) MK_FP(0x40, 0x6C);
    unsigned long s = *t; while (*t == s) ;
}
#endif

int main(int argc, char *argv[])
{
    FILE *f;
    unsigned char hdr[8];
    unsigned count, fbytes, i, j, page = 0;
    const char *name = argc > 1 ? argv[1] : "MATRIX.CAP";

    f = fopen(name, "rb");
    if (!f) { printf("Cannot open %s\n", name); return 1; }
    if (fread(hdr, 1, 8, f) != 8 ||
        hdr[0] != 'P' || hdr[1] != 'X' || hdr[2] != 'M' || hdr[3] != '1') {
        printf("Not a PXM1 file\n"); fclose(f); return 1;
    }
    count  = (unsigned)hdr[4] | ((unsigned)hdr[5] << 8);
    fbytes = (unsigned)hdr[6] | ((unsigned)hdr[7] << 8);
    if (fbytes != FBYTES) { printf("Frame size %u, expected %u\n", fbytes, FBYTES); fclose(f); return 1; }

    build_hfont();

    set_mode(0x0003);

#ifdef CPQ
    font_io(saved_font, 0);                     /* save ROM glyphs */
    { unsigned char buf[256 * 16]; int k;
      build_hfont();
      for (k = 0; k < 128 * 16; k++) buf[k] = saved_font[k];          /* ROM 0..127 */
      for (k = 0; k < 128 * 16; k++) buf[128 * 16 + k] = hfont[k];    /* box 128..255 */
      font_io(buf, 1); }
#else
    { unsigned char far *fp = (unsigned char far *) hfont;
      load_hfont(FP_SEG(fp), FP_OFF(fp)); }
#endif

    dots8();
    disable_blink();
    set_amber_palette();
    set_page(0);

    /* flush keyboard */
    { unsigned far *h = (unsigned far *) MK_FP(0x40, 0x1A);
      unsigned far *t = (unsigned far *) MK_FP(0x40, 0x1C); *h = *t; }

    for (;;) {
        fseek(f, 8L, SEEK_SET);
        for (i = 0; i < count; i++) {
            if (fread(frame, 1, fbytes, f) != fbytes) break;
#ifdef CPQ
            cpq_tick();
            blit(0);
#else
            page ^= 1;
            blit(page);
            while ( inp(0x3DA) & 0x08) ;
            set_start(page);
            while (!(inp(0x3DA) & 0x08)) ;
            for (j = 1; j < PACE; j++) vsync();
#endif
            if (keyhit()) {
                unsigned k = getkey() & 0xFF;
                if (k == 0x1B) goto done;
                if (k == 0x20)
                    for (;;) { unsigned k2 = getkey() & 0xFF;
                        if (k2 == 0x20) break; if (k2 == 0x1B) goto done; }
            }
        }
    }

done:
    set_mode(0x0003);
#ifdef CPQ
    font_io(saved_font, 1);
#endif
    fclose(f);
    return 0;
}
