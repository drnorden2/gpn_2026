/* CALIB.EXE - Compaq Portable III text-mode / font-RAM calibration probe.
 *
 * Reprograms the 256 char glyphs to the 2x4 box patterns (glyph N == pattern N)
 * via the plasma char-gen RAM (port 23C6h bit 3 maps it to B800:0000, per
 * seasip.info/John Elliott), then draws a known image -- a circle + centre cross
 * + an L-shaped corner mark -- as box-pixels into the text page.
 *
 *   ENTER     : shift the image start by +1 byte (offset shown as box digits)
 *   BACKSPACE : -1 byte
 *   ESC       : restore + exit
 *
 * Watch the plasma: if the font upload + standard B800 layout are correct, the
 * circle is round and the L-mark is top-left. Shift/wrap/interleave reveals the
 * real layout; step ENTER until it aligns, then tell me the offset.
 *
 * Build (OpenWatcom 16-bit, like player40.c):
 *   wcc -2 -ox -ms -zq -bt=dos -fo=build/calib.obj calib.c
 *   wlink system dos name build/CALIB.EXE file build/calib.obj op quiet
 */
#include <conio.h>
#include <dos.h>
#include <string.h>

#define W 160
#define H 100
#define COLS 80
#define ROWS 25
#define P23C6 0x23C6

static unsigned char font[256 * 16];
static unsigned char img[H][W];
static unsigned char cell[ROWS * COLS];

/* 3x5 box-pixel digit glyphs (offset readout) */
static const unsigned char DIG[10][5] = {
    {7,5,5,5,7},{2,6,2,2,7},{7,1,7,4,7},{7,1,7,1,7},{5,5,7,1,1},
    {7,4,7,1,7},{7,4,7,5,7},{7,1,1,1,1},{7,5,7,5,7},{7,5,7,1,7}};

static void build_font(void)
{
    int n, r, br, l, rt;
    for (n = 0; n < 256; n++)
        for (r = 0; r < 16; r++) {
            br = r >> 2;                       /* box-row 0..3 */
            l = (n >> (br * 2)) & 1;           /* left box-pixel  */
            rt = (n >> (br * 2 + 1)) & 1;      /* right box-pixel */
            font[n * 16 + r] = (l ? 0xF0 : 0) | (rt ? 0x0F : 0);
        }
}

static void load_font_cpq(void)
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xB800, 0x0000);
    unsigned char v = (unsigned char) inp(P23C6);
    int i;
    outp(P23C6, v | 0x08);                 /* map char-gen RAM into B800 */
    for (i = 0; i < 256 * 16; i++) p[i] = font[i];
    outp(P23C6, v);                        /* restore the text display   */
}

static void px(int x, int y) { if (x >= 0 && x < W && y >= 0 && y < H) img[y][x] = 1; }

static void draw_digits(unsigned val, int x0, int y0)
{
    char buf[6]; int n = 0, i, d, r, c;
    if (!val) buf[n++] = 0;
    while (val) { buf[n++] = (char)(val % 10); val /= 10; }
    for (i = 0; i < n; i++) {
        d = buf[n - 1 - i];
        for (r = 0; r < 5; r++)
            for (c = 0; c < 3; c++)
                if (DIG[d][r] & (4 >> c)) px(x0 + i * 4 + c, y0 + r);
    }
}

static void draw_scene(unsigned off)
{
    int x, y, dx, dy, d2, cx = 80, cy = 52, rad = 40;
    memset(img, 0, sizeof(img));
    for (y = 0; y < H; y++)                 /* circle outline */
        for (x = 0; x < W; x++) {
            dx = x - cx; dy = y - cy; d2 = dx * dx + dy * dy;
            if (d2 >= (rad - 1) * (rad - 1) && d2 <= (rad + 1) * (rad + 1)) px(x, y);
        }
    for (x = cx - rad; x <= cx + rad; x++) px(x, cy);   /* horizontal diameter */
    for (y = cy - rad; y <= cy + rad; y++) px(cx, y);   /* vertical diameter   */
    for (x = 0; x < 12; x++) px(x, 0);                  /* L-mark: top edge    */
    for (y = 0; y < 8; y++) px(0, y);                   /* L-mark: left edge   */
    draw_digits(off, 140, 0);                           /* offset readout (TR) */
}

static void pack(void)
{
    int cy, cx, row, col, b;
    for (cy = 0; cy < ROWS; cy++)
        for (cx = 0; cx < COLS; cx++) {
            b = 0;
            for (row = 0; row < 4; row++)
                for (col = 0; col < 2; col++)
                    if (img[cy * 4 + row][cx * 2 + col]) b |= 1 << (row * 2 + col);
            cell[cy * COLS + cx] = (unsigned char) b;
        }
}

static void blit(unsigned off)
{
    unsigned char far *v = (unsigned char far *) MK_FP(0xB800, off);
    int i;
    for (i = 0; i < ROWS * COLS; i++) { v[i * 2] = cell[i]; v[i * 2 + 1] = 0x07; }
}

void main(void)
{
    union REGS r;
    unsigned off = 0;
    int k;
    r.x.ax = 0x0003; int86(0x10, &r, &r);  /* text mode 80x25 */
    build_font();
    load_font_cpq();
    for (;;) {
        draw_scene(off);
        pack();
        blit(off);
        k = getch();
        if (k == 27) break;                /* ESC */
        if (k == 13) off++;                /* ENTER -> +1 byte */
        else if (k == 8 && off) off--;     /* BACKSPACE -> -1  */
    }
    r.x.ax = 0x0003; int86(0x10, &r, &r);  /* reload BIOS font + clear */
}
