/* PLAYER.EXE -- box-pixel movie player (Compaq Portable III concept, 16-bit/286).
 *
 * Streams MOVIE.BIN ('PXM1' | u16 count | u16 frame_bytes | frames...), expands
 * each 2000-byte frame via a transposed 256-entry LUT straight into a RAM
 * framebuffer in scanline order, then rep-movsw blits it to VGA mode 12h. No
 * artificial frame cap -- runs as fast as the CPU allows (the point: a 286 must
 * keep up). Dumps frame 0 to DUMP.BIN for host verification.
 *
 * Build (Open Watcom 16-bit / 286):
 *   wcc -2 -ox -ms -zq -bt=dos -fo=player.obj player.c
 *   wlink system dos name PLAYER.EXE file player.obj
 * Defines:
 *   -dVIEW   loop forever until a key (default: one pass, then exit)
 *   -dBENCH  time a ~4s pass and write RESULT.TXT (frames=.. ticks=..)
 */
#include <stdio.h>
#include <string.h>
#include <i86.h>
#include <conio.h>

#define COLS    80
#define ROWS    25
#define STRIDE  80
#define FBSIZE  (STRIDE * 400)
#define FRAMEB  2000

static unsigned char lutT[16][256];        /* lutT[row_in_cell][cell_byte] -> 8px */
static unsigned char frame[FRAMEB];
static unsigned char fb[FBSIZE];

/* bit = boxrow*2 + col; col0 = left 4px (0xF0), col1 = right 4px (0x0F).
 * Transposed so the hot loop indexes a flat 256-entry table per scanline. */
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

/* frame -> fb, scanline order, flat gather (compiler keeps rl/dst/src in regs) */
static void render(void)
{
    int cy, rr, cx;
    unsigned char *rl, *dst, *src;
    for (cy = 0; cy < ROWS; cy++) {
        src = frame + cy * COLS;
        for (rr = 0; rr < 16; rr++) {
            rl = lutT[rr];
            dst = fb + (unsigned)(cy * 16 + rr) * STRIDE;
            for (cx = 0; cx < COLS; cx++)
                dst[cx] = rl[src[cx]];
        }
    }
}

static void set_mode(unsigned m) { union REGS r; r.x.ax = m; int86(0x10, &r, &r); }

#define PAGE1 0x8000               /* 2nd page: 32000-B pages at A000:0000 and A000:8000 */

static void blit(unsigned off)     /* rep movsw fb -> the given (off-screen) VGA page */
{
    _fmemcpy((unsigned char far *) MK_FP(0xA000, off), fb, FBSIZE);
}

/* Flip the DISPLAYED page via the CRTC start address (mode 12h is byte-addressed,
   so the start address == the A000 byte offset). Instant, no copy of visible VRAM. */
static void set_start(unsigned off)
{
    outp(0x3D4, 0x0C); outp(0x3D5, (unsigned char)(off >> 8));   /* start addr high */
    outp(0x3D4, 0x0D); outp(0x3D5, (unsigned char)(off & 0xFF)); /* start addr low  */
}

/* Mode 12h scans 480 lines but a box page is only 400 (32000 B); with two pages
   32000 apart the bottom 80 lines bleed the OTHER page in. Shrink the visible area
   to 400 lines (Vertical Display Enable End 479->399) so display == page. */
static void set_400_lines(void)
{
    outp(0x3D4, 0x12); outp(0x3D5, 0x8F);   /* CRTC vertical display end = 399 */
}

static void vsync(void)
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

static unsigned long ticks(void)   /* BIOS 18.2 Hz tick counter */
{
    return *(unsigned long far *) MK_FP(0x40, 0x6C);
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
    set_mode(0x0012);                       /* 640x480x16 planar */
    set_400_lines();                        /* -> 640x400 so the 2nd page can't bleed in */
    outp(0x3C4, 0x02); outp(0x3C5, 0x0F);   /* all planes -> mono white/black */

#ifdef BENCH
    {
        /* Measure render throughput to a LINEAR 1bpp framebuffer -- the real
         * Portable III path (expand straight into VRAM, no planar penalty, no
         * separate blit). Frame preloaded so we time the CPU-bound expand. */
        unsigned long start, frames = 0, el;
        fread(frame, 1, FRAMEB, f);
        start = ticks();
        while (ticks() - start < 73) {      /* ~4 s */
            render();                       /* writes 32000 bytes into fb (=VRAM) */
            frames++;
        }
        el = ticks() - start;
        set_mode(0x0003);
        {
            FILE *r = fopen("RESULT.TXT", "w");
            if (r) { fprintf(r, "frames=%lu ticks=%lu\n", frames, el); fclose(r); }
        }
    }
#else
    {
        int dumped = 0;
        unsigned page = 0;                          /* page 0 shown after mode set */
        for (;;) {
            for (i = 0; i < count; i++) {
                if (fread(frame, 1, FRAMEB, f) != FRAMEB) break;
                render();
                if (!dumped) {
                    FILE *d = fopen("DUMP.BIN", "wb");
                    if (d) { fwrite(fb, 1, FBSIZE, d); fclose(d); }
                    dumped = 1;
                }
                /* DOUBLE BUFFER: draw to the OFF-screen page, then flip at retrace. */
                page ^= 1;
                blit(page ? PAGE1 : 0);                 /* render off-screen -> no tear */
                while (inp(0x3DA) & 0x08) ;             /* wait out any current retrace */
                set_start(page ? PAGE1 : 0);            /* arm flip; latches next retrace */
                while (!(inp(0x3DA) & 0x08)) ;          /* retrace hit -> flip is live */
                if (keyhit()) goto done;
            }
            fseek(f, 8L, SEEK_SET);
#ifndef VIEW
            break;
#endif
        }
    done:
        set_start(0);                                   /* restore page 0 for text mode */
        set_mode(0x0003);
    }
#endif
    fclose(f);
    return 0;
}
