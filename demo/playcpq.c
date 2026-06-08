/* PLAYCPQ.EXE - fast text-mode box-pixel movie player for the Compaq Portable III.
 *
 * Proven by CALIB: reprogram the 256 glyphs to the box patterns via the plasma
 * char-gen RAM (port 23C6h bit 3 -> B800:0000), use the native 80x25 text mode
 * (8x16 cells = 640x400 on the plasma), and a frame is just 2000 character-byte
 * writes -- the controller expands byte->pixels for free (the ~0-CPU fast path).
 *
 * Loops MOVIE.BIN (PXM1 hdr + u16 count + u16 frame_bytes + count*2000 frames),
 * vsync-paced, until any key. ESC/key restores the BIOS font + exits.
 *
 * Build: wcc -2 -ox -ms -zq -bt=dos -fo=build/playcpq.obj playcpq.c
 *        wlink system dos name build/PLAYCPQ.EXE file build/playcpq.obj op quiet
 */
#include <conio.h>
#include <dos.h>
#include <stdio.h>

#define COLS 80
#define ROWS 25
#define CELLS (COLS * ROWS)        /* 2000 */
#define P23C6 0x23C6

static unsigned char font[256 * 16];
static unsigned char saved_font[256 * 16];   /* original BIOS glyphs, restored on exit */
static unsigned char frame[CELLS];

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

static void load_font_cpq(void)
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xB800, 0x0000);
    unsigned char v = (unsigned char) inp(P23C6);
    int i;
    outp(P23C6, v | 0x08);
    for (i = 0; i < 256 * 16; i++) p[i] = font[i];
    outp(P23C6, v);
}

static void save_font(void)        /* read the BIOS glyphs before we clobber them */
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xB800, 0x0000);
    unsigned char v = (unsigned char) inp(P23C6);
    int i;
    outp(P23C6, v | 0x08);
    for (i = 0; i < 256 * 16; i++) saved_font[i] = p[i];
    outp(P23C6, v);
}

static void restore_font(void)     /* MUST run on exit or the prompt stays box-garbage */
{
    unsigned char far *p = (unsigned char far *) MK_FP(0xB800, 0x0000);
    unsigned char v = (unsigned char) inp(P23C6);
    int i;
    outp(P23C6, v | 0x08);
    for (i = 0; i < 256 * 16; i++) p[i] = saved_font[i];
    outp(P23C6, v);
}

static void blit(void)             /* per-frame: write char + attr per cell (as CALIB did) */
{
    unsigned char far *v = (unsigned char far *) MK_FP(0xB800, 0x0000);
    int i;
    for (i = 0; i < CELLS; i++) { v[i * 2] = frame[i]; v[i * 2 + 1] = 0x07; }
}

static void wait_tick(void)        /* pace via the BIOS 18.2 Hz tick -- cannot hang
                                    * (the plasma doesn't drive the 3DA retrace bit) */
{
    volatile unsigned long far *t = (volatile unsigned long far *) MK_FP(0x0040, 0x006C);
    unsigned long s = *t;
    while (*t == s) ;              /* volatile -> re-read each iter (else -ox spins forever) */
}

void main(void)
{
    union REGS r;
    FILE *f;
    unsigned char hdr[8];
    unsigned count, i;

    f = fopen("MOVIE.BIN", "rb");
    if (!f) { printf("MOVIE.BIN not found\n"); return; }
    if (fread(hdr, 1, 8, f) != 8) { fclose(f); return; }
    count = hdr[4] | (hdr[5] << 8);

    r.x.ax = 0x0003; int86(0x10, &r, &r);
    save_font();                   /* keep the BIOS glyphs so we can put them back */
    build_font();
    load_font_cpq();

    for (;;) {                     /* loop the clip until a key */
        fseek(f, 8L, SEEK_SET);
        for (i = 0; i < count; i++) {
            if (fread(frame, 1, CELLS, f) != CELLS) break;
            wait_tick();
            blit();
            if (kbhit()) { getch(); goto done; }
        }
    }
done:
    restore_font();                /* the "don't get doomed" line: BIOS font back */
    fclose(f);
    r.x.ax = 0x0003; int86(0x10, &r, &r);   /* clear to text */
}
