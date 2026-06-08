/* SHADE.EXE - show the Portable III plasma's brightness levels.
 *
 * Per VIDEO.md/seasip: port 23C6h bits 5-7 select what the text attribute's
 * intensity bit means; value 4 = HALF-INTENSITY. With that set, a cell's
 * foreground-intensity bit (attr bit 3) picks full vs dim. Combined with the
 * box-pixel font, each cell is off / dim / full -> a few real brightness levels
 * (per cell, not per box-pixel). Four vertical bands demonstrate it:
 *   OFF (blank) | DIM solid | FULL solid | DITHERED-full (checker)
 * Press any key to exit. Saves+restores the font and 23C6h (no "doomed" prompt).
 *
 * Build: wcc -2 -ox -ms -zq -bt=dos -fo=build/shade.obj shade.c
 *        wlink system dos name build/SHADE.EXE file build/shade.obj op quiet
 */
#include <conio.h>
#include <dos.h>

#define COLS 80
#define ROWS 25
#define P23C6 0x23C6

static unsigned char font[256 * 16];
static unsigned char saved_font[256 * 16];

static void build_font(void)
{
    int n, r, br, l, rt;
    for (n = 0; n < 256; n++)
        for (r = 0; r < 16; r++) {
            br = r >> 2;
            l = (n >> (br * 2)) & 1;
            rt = (n >> (br * 2 + 1)) & 1;
            font[n * 16 + r] = (l ? 0xF0 : 0) | (rt ? 0x0F : 0);
        }
}

static void font_io(unsigned char *buf, int wr)
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xB800, 0x0000);
    unsigned char v = (unsigned char) inp(P23C6);
    int i;
    outp(P23C6, v | 0x08);                 /* map char-gen RAM in (preserves bits 5-7) */
    for (i = 0; i < 256 * 16; i++) { if (wr) p[i] = buf[i]; else buf[i] = p[i]; }
    outp(P23C6, v);                        /* back to the text display + same mode bits */
}

void main(void)
{
    union REGS r;
    unsigned char far *v;
    unsigned char old23c6;
    int cy, cx;
    unsigned char ch, at;

    r.x.ax = 0x0003; int86(0x10, &r, &r);  /* text mode */
    old23c6 = (unsigned char) inp(P23C6);
    outp(P23C6, (old23c6 & ~0xE0) | 0x80); /* bits 5-7 = 4 -> half-intensity mode */

    font_io(saved_font, 0);                /* save BIOS glyphs */
    build_font();
    font_io(font, 1);                      /* upload box-pattern glyphs */

    v = (unsigned char far *) MK_FP(0xB800, 0x0000);
    for (cy = 0; cy < ROWS; cy++)
        for (cx = 0; cx < COLS; cx++) {
            if (cx < 20)      { ch = 0x00; at = 0x07; }            /* OFF (blank)        */
            else if (cx < 40) { ch = 0xFF; at = 0x07; }            /* DIM  (intensity 0) */
            else if (cx < 60) { ch = 0xFF; at = 0x0F; }            /* FULL (intensity 1) */
            else              { ch = ((cx + cy) & 1) ? 0xFF : 0x00; at = 0x0F; } /* dithered full */
            v[(cy * COLS + cx) * 2] = ch;
            v[(cy * COLS + cx) * 2 + 1] = at;
        }

    getch();

    font_io(saved_font, 1);                /* restore BIOS glyphs */
    outp(P23C6, old23c6);                  /* restore intensity mode */
    r.x.ax = 0x0003; int86(0x10, &r, &r);
}
