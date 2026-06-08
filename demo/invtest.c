/* INVTEST.EXE -- inverse-video / half-font probe for the Compaq Portable III plasma.
 *
 * Confirms the ONE unverified assumption behind captioned (.CAP) playback: that in
 * NORMAL text mode (port 23C6h bits 5-7 = 0, NOT the half-intensity shaded mode) the
 * panel lights a BACKGROUND colour -- so a dark box glyph shown with the inverse
 * attribute (0x70) becomes a fully-lit cell. That is exactly how the half-font +
 * inversion scheme (concepts/half-font-inversion.md) draws the bright "mostly-lit"
 * cells with only 128 glyphs. The probe loads the half-font (box glyphs in codes
 * 128..255, ROM ASCII kept in 0..127) so the labels are real text -- itself a live
 * demo of text + box-graphics coexisting.
 *
 * Read it on the plasma over the bridge/ loop:
 *   if C and E light AMBER -> inverse video works -> .CAP is valid on this hardware.
 *   if they stay BLACK     -> the panel can't light a bg in normal mode either;
 *                             switch caption cells to ALT-FONT mode (23C6h = 3).
 *
 *   wcc -2 -ox -ms -zq -bt=dos -fo=build/invtest.obj invtest.c
 *   wlink system dos name build/INVTEST.EXE file build/invtest.obj op quiet
 * Define -dCPQ for the real Portable III (23C6h font-RAM upload, ROM glyphs preserved).
 */
#include <stdio.h>
#include <i86.h>
#include <conio.h>
#include <dos.h>

#define COLS  80
#define ROWS  25
#define TSEG  0xB800
#define K_ESC 0x1B

static unsigned char hfont[128 * 16];        /* 128 box glyphs -> codes 128..255 */
#ifdef CPQ
static unsigned char font[256 * 16];
static unsigned char saved_font[256 * 16];
#endif

/* box glyph for pattern c (same formula as textplayer.c): bit = boxrow*2 + col */
static void build_hfont(void)
{
    int c, r, brow;
    for (c = 0; c < 128; c++)
        for (r = 0; r < 16; r++) {
            brow = r >> 2;
            hfont[c * 16 + r] = (unsigned char)
                (((c >> (brow * 2)) & 1 ? 0xF0 : 0) |
                 ((c >> (brow * 2 + 1)) & 1 ? 0x0F : 0));
        }
}

static void set_mode(unsigned m) { union REGS r; r.x.ax = m; int86(0x10, &r, &r); }
static unsigned getkey(void) { union REGS r; r.h.ah = 0; int86(0x16, &r, &r); return r.x.ax; }
static void dots8(void) { outp(0x3C4, 0x01); outp(0x3C5, inp(0x3C5) | 0x01); }

#ifndef CPQ
void load_hfont(unsigned seg, unsigned off);     /* INT10 1110h: 128 glyphs at code 128 */
#pragma aux load_hfont =         \
    "push bp" "mov es, ax" "mov bp, dx" \
    "mov ax, 1110h" "mov bx, 1000h" "mov cx, 128" "mov dx, 128" \
    "int 10h" "pop bp"           \
    parm [ax] [dx] modify [ax bx cx dx es];
#else
static void font_io(unsigned char *buf, int wr)
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xB800, 0x0000);
    unsigned char v = (unsigned char) inp(0x23C6);
    int i;
    outp(0x23C6, v | 0x08);
    for (i = 0; i < 256 * 16; i++) { if (wr) p[i] = buf[i]; else buf[i] = p[i]; }
    outp(0x23C6, v);
}
#endif

static void cell(int row, int col, unsigned char ch, unsigned char at)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    unsigned o = ((unsigned) row * COLS + col) << 1;
    v[o] = ch; v[o + 1] = at;
}
static void text_at(int row, int col, const char *s, unsigned char at)
{
    while (*s) cell(row, col++, (unsigned char) *s++, at);
}
static void bar(int row, int col, int w, unsigned char ch, unsigned char at)
{
    int i;
    for (i = 0; i < w; i++) cell(row, col + i, ch, at);
}

int main(void)
{
    set_mode(0x0003);
#ifdef CPQ
    font_io(saved_font, 0);                          /* keep the ROM glyphs */
    build_hfont();
    { int i;
      for (i = 0; i < 128 * 16; i++) font[i] = saved_font[i];          /* 0..127 = ROM */
      for (i = 0; i < 128 * 16; i++) font[128 * 16 + i] = hfont[i]; }  /* 128..255 = box */
    outp(0x23C6, inp(0x23C6) & ~0xE0);               /* NORMAL intensity (not half-int) */
    font_io(font, 1);
#else
    build_hfont();
    { unsigned char far *fp = (unsigned char far *) hfont;
      load_hfont(FP_SEG(fp), FP_OFF(fp)); }          /* box -> 128..255; ROM stays 0..127 */
    dots8();
#endif

    text_at(1, 2,  "INVERSE-VIDEO / HALF-FONT PROBE  (normal text mode)", 0x0F);
    text_at(2, 2,  "A .CAP bright cell = a dark box glyph shown inverse.", 0x07);

    text_at(5, 2,  "A) attr 07  box-pixels DIM amber .........", 0x07); bar(5, 46, 12, 0xD5, 0x07);
    text_at(7, 2,  "B) attr 0F  box-pixels BRIGHT amber ......", 0x07); bar(7, 46, 12, 0xD5, 0x0F);
    text_at(9, 2,  "C) attr 70  should be a SOLID AMBER bar ..", 0x07); bar(9, 46, 12, 0x20, 0x70);

    text_at(12, 2, "D) box glyph 80h (pattern 0) attr 07 = BLACK ..", 0x07); bar(12, 50, 6, 0x80, 0x07);
    text_at(14, 2, "E) SAME box glyph 80h        attr 70 = AMBER? .", 0x07); bar(14, 50, 6, 0x80, 0x70);

    text_at(17, 2, "If C and E light AMBER -> inverse video works ->", 0x0F);
    text_at(18, 2, "   .CAP captions are valid on this plasma.", 0x07);
    text_at(19, 2, "If they stay BLACK -> use ALT-FONT mode (23C6h=3).", 0x07);
    text_at(22, 2, "ESC = exit", 0x08);

    while ((getkey() & 0xFF) != K_ESC) ;
    set_mode(0x0003);
    return 0;
}
