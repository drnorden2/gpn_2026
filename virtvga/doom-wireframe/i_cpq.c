/* i_cpq.c -- Compaq Portable III plasma text-mode backend for FastDoom
 *
 * MODE_CPQ: 160x100 palette-index backbuffer -> 80x25 VGA text mode with
 * half-pixel box font.  Each text cell covers 2x4 source pixels (8 sub-
 * pixels).  Sub-pixels are mapped to amber levels 0/1/2 via a palette LUT,
 * then encoded as half-font box chars (codes 128..255) + amber attrs.
 *
 * Amber attrs:
 *   0x07 = full amber fg on black     0x70 = black fg on full amber bg
 *   0x08 = dim  amber fg on black     0x80 = black fg on dim  amber bg
 *   0x00 = black on black             (blink disabled -> bit7 = bright bg)
 *
 * On real Compaq Portable III hardware the plasma panel is inherently amber.
 * In DOSBox we remap DAC slot 7 -> full amber, ATC[8]->DAC48 -> dim amber.
 *
 * Font loading uses direct VGA port I/O (plane-2 write at 0xA0000), which
 * works in the DOS32A 32-bit flat model without BIOS far-pointer issues.
 */
#include <string.h>
#include <dos.h>
#include <conio.h>

#include "doomtype.h"
#include "i_ibm.h"
#include "v_video.h"
#include "i_system.h"
#include "i_gamma.h"
#include "i_cpq.h"

#if defined(MODE_CPQ)

#define CPQ_COLS  80
#define CPQ_ROWS  25

#define ATTR_OFF      0x00
#define ATTR_DIM_FG   0x08
#define ATTR_FULL_FG  0x07
#define ATTR_DIM_BG   0x80
#define ATTR_FULL_BG  0x70

/* 14 palettes x 256 entries: palette_index -> amber level 0/1/2 */
static byte lutamber[14 * 256];
byte *ptrlutamber;

/* 128 box glyphs for char codes 128..255.
 * Glyph index n encodes bit pattern n on a 2x4 sub-pixel grid:
 *   bit 0 = row-group 0 left,  bit 1 = row-group 0 right
 *   bit 2 = row-group 1 left,  bit 3 = row-group 1 right
 *   bit 4 = row-group 2 left,  bit 5 = row-group 2 right
 *   bit 6 = row-group 3 left,  bit 7 = row-group 3 right
 * Each row-group spans 4 VGA scan lines.
 * Byte encoding: 0xF0 = left 4 dots on, 0x0F = right 4 dots on.
 */
static byte hfont[128 * 16];

static void build_hfont(void)
{
    int c, r, brow;
    for (c = 0; c < 128; c++)
        for (r = 0; r < 16; r++) {
            brow = r >> 2;
            hfont[c * 16 + r] = (byte)
                (((c >> (brow * 2))     & 1 ? 0xF0 : 0) |
                 ((c >> (brow * 2 + 1)) & 1 ? 0x0F : 0));
        }
}

/* Load our 128 glyphs into VGA character generator plane 2 at char codes
 * 128..255 via direct I/O.  Works in DOS32A flat model (0xA0000 is the
 * physical address, accessible as a plain flat pointer).
 * Chars 0..127 are left as the ROM ASCII font. */
static void load_font_vga(void)
{
    byte *fp = (byte *)0xA0000;
    int i, row;

    /* Switch to sequential plane-2 write */
    outp(0x3C4, 0x02); outp(0x3C5, 0x04);   /* seq map mask: plane 2 */
    outp(0x3C4, 0x04); outp(0x3C5, 0x07);   /* seq memory mode: sequential */
    outp(0x3CE, 0x04); outp(0x3CF, 0x02);   /* gc read map: plane 2 */
    outp(0x3CE, 0x05); outp(0x3CF, 0x00);   /* gc mode: write-0, read-0 */
    outp(0x3CE, 0x06); outp(0x3CF, 0x00);   /* gc misc: A0000-BFFFF, seq */

    for (i = 0; i < 128; i++) {
        byte *dest = fp + (128 + i) * 32;   /* 32-byte slots; 16 used */
        for (row = 0; row < 16; row++)
            dest[row] = hfont[i * 16 + row];
        for (row = 16; row < 32; row++)
            dest[row] = 0;
    }

    /* Restore text-mode memory map */
    outp(0x3C4, 0x02); outp(0x3C5, 0x03);   /* seq map mask: planes 0+1 */
    outp(0x3C4, 0x04); outp(0x3C5, 0x02);   /* seq memory mode: odd/even */
    outp(0x3CE, 0x04); outp(0x3CF, 0x00);   /* gc read map: plane 0 */
    outp(0x3CE, 0x05); outp(0x3CF, 0x10);   /* gc mode: odd/even */
    outp(0x3CE, 0x06); outp(0x3CF, 0x0E);   /* gc misc: B8000-BFFFF, odd/even */
}

/* Remap VGA DAC so attr-7 and attr-8 display as amber.
 * Full amber: DAC[7] -> (63,43,0).
 * Dim  amber: ATC[8] -> DAC[48] -> (32,22,0). */
static void set_amber_palette(void)
{
    outp(0x3C8, 7);
    outp(0x3C9, 63); outp(0x3C9, 43); outp(0x3C9, 0);

    outp(0x3C8, 48);
    outp(0x3C9, 32); outp(0x3C9, 22); outp(0x3C9, 0);

    inp(0x3DA);                  /* reset ATC flip-flop */
    outp(0x3C0, 0x08);           /* ATC register 8 ... */
    outp(0x3C0, 48);             /* ... -> DAC slot 48 = dim amber */
    inp(0x3DA);
    outp(0x3C0, 0x20);           /* re-enable display */
}

void CPQ_InitGraphics(void)
{
    union REGS r;

    /* 80x25 color text mode */
    r.h.ah = 0x00; r.h.al = 0x03;
    int386(0x10, &r, &r);

    /* hide cursor */
    r.h.ah = 0x01; r.w.cx = 0x2000;
    int386(0x10, &r, &r);

    /* disable blink: ATC mode register bit 3 */
    inp(0x3DA);
    outp(0x3C0, 0x10 | 0x20);      /* ATC reg 0x10, display enable */
    outp(0x3C0, inp(0x3C1) & ~0x08); /* clear blink enable bit */
    inp(0x3DA);
    outp(0x3C0, 0x20);

    set_amber_palette();

    pcscreen = destscreen = backbuffer;
}

/* Build the palette LUT: DOOM palette entry -> amber level 0/1/2.
 * Called with 14*256*3 bytes (14 DOOM palettes for damage/pickup states). */
void I_ProcessPalette(byte *palette)
{
    int i;
    byte *ptr = gammatable;

    for (i = 0; i < 14 * 256; i++, palette += 3) {
        int rv, gv, bv, luma;
        rv = ptr[palette[0]];
        gv = ptr[palette[1]];
        bv = ptr[palette[2]];
        /* Rec.709 luma, integer approximation */
        luma = (rv * 54 + gv * 183 + bv * 19) >> 8;
        if (luma < 8)        lutamber[i] = 0;
        else if (luma < 96)  lutamber[i] = 1;
        else                 lutamber[i] = 2;
    }
}

void I_SetPalette(int numpalette)
{
    ptrlutamber = lutamber + numpalette * 256;
}

/* Block chars for density mapping (CP437) */
static const byte blkchr[9] = {
    0x20,               /* 0/8 empty  */
    0xB0, 0xB0,         /* 1-2/8  ░   */
    0xB1, 0xB1,         /* 3-4/8  ▒   */
    0xB2, 0xB2,         /* 5-6/8  ▓   */
    0xDB, 0xDB          /* 7-8/8  █   */
};

/* Blit backbuffer[160x100] -> B800 text VRAM as 80x25 text cells.
 * Each text cell covers 2x4 source pixels. We count lit sub-pixels (level>0)
 * to pick a CP437 density char, and use max_lv to pick the amber attribute. */
void I_FinishUpdate(void)
{
    unsigned short *dst = (unsigned short *)0xB8000;
    const byte *src = backbuffer;
    int row, col, dr, dc;

    for (row = 0; row < CPQ_ROWS; row++) {
        for (col = 0; col < CPQ_COLS; col++) {
            int lit = 0, max_lv = 0;
            for (dr = 0; dr < 4; dr++) {
                for (dc = 0; dc < 2; dc++) {
                    byte px = src[(row * 4 + dr) * 160 + col * 2 + dc];
                    int lv = ptrlutamber[px];
                    if (lv > 0) lit++;
                    if (lv > max_lv) max_lv = lv;
                }
            }
            {
                int attr = (max_lv == 2) ? ATTR_FULL_FG :
                           (max_lv == 1) ? ATTR_DIM_FG  : ATTR_OFF;
                *dst++ = (unsigned short)((attr << 8) | blkchr[lit]);
            }
        }
    }
}

#endif /* MODE_CPQ */
