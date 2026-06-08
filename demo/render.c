/* RENDER.EXE -- Compaq Portable III box-pixel renderer (16-bit, 286 target).
 *
 * Reads FRAME.BIN (2000 bytes = 80x25 cells). Builds a 256-entry LUT mapping
 * each cell byte to its 8x16 1bpp pixel block, then expands the frame into a
 * 640x400 1bpp framebuffer (32000 bytes) -- the exact monochrome VRAM layout
 * of the Portable III plasma. Dumps that framebuffer to DUMP.BIN for host
 * verification, then displays it via VGA mode 12h so a windowed DOSBox run
 * shows the real 640x400 image.
 *
 * Build (Open Watcom, 16-bit / 286):
 *   wcc  -2 -ox -ms -zq -bt=dos -fo=render.obj render.c
 *   wlink system dos name RENDER.EXE file render.obj
 */
#include <stdio.h>
#include <i86.h>
#include <conio.h>

#define COLS    80
#define ROWS    25
#define STRIDE  80                 /* bytes per 640px scanline */
#define FBSIZE  (STRIDE * 400)     /* 32000 */

static unsigned char frame[COLS * ROWS];   /* 2000 */
static unsigned char lut[256][16];         /* byte -> 8x16 cell, 1 byte/row */
static unsigned char fb[FBSIZE];           /* 640x400 1bpp */

/* bit = row*2 + col;  col0 = left 4px (0xF0), col1 = right 4px (0x0F) */
static void build_lut(void)
{
    int n, r, brow;
    for (n = 0; n < 256; n++)
        for (r = 0; r < 16; r++) {
            brow = r >> 2;
            lut[n][r] = (unsigned char)
                (((n >> (brow * 2)) & 1 ? 0xF0 : 0) |
                 ((n >> (brow * 2 + 1)) & 1 ? 0x0F : 0));
        }
}

static int read_frame(void)
{
    FILE *f = fopen("FRAME.BIN", "rb");
    size_t got;
    if (!f) return 0;
    got = fread(frame, 1, sizeof(frame), f);
    fclose(f);
    return got == sizeof(frame);
}

/* each cell is exactly 1 byte (8px) wide, so its byte column == cx */
static void render(void)
{
    int cy, cx, r;
    unsigned char b, *p, *rowbase;
    for (cy = 0; cy < ROWS; cy++) {
        rowbase = &fb[(cy * 16) * STRIDE];
        for (cx = 0; cx < COLS; cx++) {
            b = frame[cy * COLS + cx];
            p = rowbase + cx;
            for (r = 0; r < 16; r++) { *p = lut[b][r]; p += STRIDE; }
        }
    }
}

static void dump(void)
{
    FILE *f = fopen("DUMP.BIN", "wb");
    if (f) { fwrite(fb, 1, sizeof(fb), f); fclose(f); }
}

static void set_mode(unsigned m)
{
    union REGS r; r.x.ax = m; int86(0x10, &r, &r);
}

static void show(void)
{
    unsigned char far *vid = (unsigned char far *) MK_FP(0xA000, 0);
    unsigned i;
    set_mode(0x0012);                        /* 640x480x16 planar */
    outp(0x3C4, 0x02); outp(0x3C5, 0x0F);    /* map mask = all 4 planes -> white */
    for (i = 0; i < FBSIZE; i++) vid[i] = fb[i];   /* fills top 400 of 480 rows */
}

static void wait2s(void)
{
    union REGS r;
    r.h.ah = 0x86; r.x.cx = 0x001E; r.x.dx = 0x8480;   /* 2,000,000 us */
    int86(0x15, &r, &r);
}

/* Keep the image on screen up to ~30s, or until a key is pressed. Watches the
 * BIOS keyboard buffer (0040:001A head / 001C tail) so we don't depend on
 * int86 exposing ZF. Built only with -dVIEW. */
static void hold(void)
{
    unsigned far *head = (unsigned far *) MK_FP(0x40, 0x1A);
    unsigned far *tail = (unsigned far *) MK_FP(0x40, 0x1C);
    union REGS r;
    int i;
    for (i = 0; i < 60; i++) {
        if (*head != *tail) break;
        r.h.ah = 0x86; r.x.cx = 0x0007; r.x.dx = 0xA120;   /* ~0.5 s */
        int86(0x15, &r, &r);
    }
}

int main(void)
{
    if (!read_frame()) { printf("FRAME.BIN missing or short\n"); return 1; }
    build_lut();
    render();
    dump();
    show();
#ifdef VIEW
    hold();
#else
    wait2s();
#endif
    set_mode(0x0003);
    return 0;
}
