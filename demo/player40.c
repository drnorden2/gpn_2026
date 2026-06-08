/* PLAYER.EXE -- Compaq Portable III movie player, NATIVE 640x400 graphics.
 *
 * Uses the documented Portable III / AT&T 6300 / Olivetti M24 hi-res mode:
 *   - set video mode 40h via INT 10h AX=0040h
 *   - framebuffer at B800, 1bpp, 4-BANK INTERLEAVE:
 *       scanline N -> B800 : (N & 3)*0x2000 + (N >> 2)*80
 *     banks B800/BA00/BC00/BE00 hold lines 0,4,8.. / 1,5,9.. / 2,6,10.. / 3,7,11..
 *   - NO VGA registers (this is CGA-class, not VGA).
 *
 * Streams MOVIE.BIN ('PXM1'|u16 count|u16 fb|frames), LUT-expands each 2000-byte
 * box frame straight into the interleaved framebuffer. Loops until a key.
 *
 * NOTE: built from spec; DOSBox cannot emulate mode 40h, so this needs a real
 * Portable III (or 86Box) to verify. If the picture is scrambled in 4 horizontal
 * bands, the interleave constant is wrong -- say so and it's a one-line fix.
 *
 *   wcc -2 -ox -ms -zq -bt=dos -fo=player40.obj player40.c
 *   wlink system dos name PLAYER.EXE file player40.obj
 */
#include <stdio.h>
#include <i86.h>
#include <conio.h>

#define COLS    80
#define ROWS    25
#define FRAMEB  2000
#define VSEG    0xB800

static unsigned char lutT[16][256];     /* lutT[row_in_cell][cell_byte] -> 8px */
static unsigned char frame[FRAMEB];

static void build_lut(void)
{
    int r, n, brow;
    for (r = 0; r < 16; r++) {
        brow = r >> 2;
        for (n = 0; n < 256; n++)
            lutT[r][n] = (unsigned char)
                (((n >> (brow * 2)) & 1 ? 0xF0 : 0) |
                 ((n >> (brow * 2 + 1)) & 1 ? 0x0F : 0));
    }
}

/* expand frame straight into the 4-bank-interleaved B800 framebuffer */
static void render(void)
{
    int N, cx;
    unsigned char *rl, *src;
    unsigned char far *dst;
    for (N = 0; N < 400; N++) {
        rl  = lutT[N & 15];
        src = frame + (N >> 4) * COLS;
        dst = (unsigned char far *) MK_FP(VSEG,
                  ((unsigned)(N & 3) << 13) + (unsigned)(N >> 2) * 80);
        for (cx = 0; cx < COLS; cx++)
            dst[cx] = rl[src[cx]];
    }
}

static void set_mode(unsigned m) { union REGS r; r.x.ax = m; int86(0x10, &r, &r); }

static void vsync(void)          /* CGA-compatible vertical retrace (3DA bit 3) */
{
    while (inp(0x3DA) & 0x08) ;
    while (!(inp(0x3DA) & 0x08)) ;
}

static int keyhit(void)
{
    unsigned far *h = (unsigned far *) MK_FP(0x40, 0x1A);
    unsigned far *t = (unsigned far *) MK_FP(0x40, 0x1C);
    return *h != *t;
}

int main(void)
{
    FILE *f = fopen("MOVIE.BIN", "rb");
    unsigned char hdr[8];
    unsigned count, i;

    if (!f) { printf("MOVIE.BIN missing\n"); return 1; }
    if (fread(hdr, 1, 8, f) != 8 ||
        hdr[0] != 'P' || hdr[1] != 'X' || hdr[2] != 'M' || hdr[3] != '1') {
        printf("bad movie header\n"); fclose(f); return 1;
    }
    count = (unsigned) hdr[4] | ((unsigned) hdr[5] << 8);

    build_lut();
    set_mode(0x0040);                       /* Portable III 640x400 mono graphics */

    { unsigned far *h = (unsigned far *) MK_FP(0x40, 0x1A);
      unsigned far *t = (unsigned far *) MK_FP(0x40, 0x1C); *h = *t; }   /* flush key */

    for (;;) {
        for (i = 0; i < count; i++) {
            if (fread(frame, 1, FRAMEB, f) != FRAMEB) break;
            vsync();
            render();
            if (keyhit()) goto done;
        }
        fseek(f, 8L, SEEK_SET);
    }
done:
    set_mode(0x0003);                       /* back to text */
    fclose(f);
    return 0;
}
