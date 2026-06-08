/* SOUNDCHK.EXE -- minimal Sound Blaster soundcheck for the Compaq + AWE32 (CT3600).
 *
 * Step ZERO of the audio leg: does the SB16 DSP answer at the BLASTER base, and
 * does its DAC make sound? Uses ONLY the base I/O port -- DSP reset (detect) plus
 * DIRECT-DAC output (cmd 0x10) -- with NO DMA channel and NO IRQ. That isolates
 * "card present + DAC works" from the PnP DMA/IRQ assignment a 286 (no PnP BIOS)
 * can't do automatically, so it's the cleanest first test before SBPLAY's DMA path.
 *
 *   SOUNDCHK            (reads BLASTER env; falls back to A220 I5 D1)
 *
 * Prints FOUND / NOT FOUND loudly (no silent fallback), then plays a ~1.5 s square
 * tone through the DAC. Hear it => card + DAC good, SBPLAY's DMA path is next.
 *
 *   wcc -2 -ox -ms -zq -bt=dos -fo=soundchk.obj soundchk.c
 *   wlink system dos name SOUNDCHK.EXE file soundchk.obj
 */
#include <stdio.h>
#include <stdlib.h>
#include <conio.h>

static unsigned sb_base = 0x220;
static unsigned sb_irq  = 5;
static unsigned sb_dma  = 1;

/* BLASTER env parse: "A220 I5 D1 H5 P330 T6" -- we only need A/I/D. */
static void parse_blaster(void)
{
    char *b = getenv("BLASTER"), *p;
    if (!b) return;
    for (p = b; *p; ++p) {
        if (*p == 'A' || *p == 'a') sb_base = (unsigned) strtol(p + 1, NULL, 16);
        else if (*p == 'I' || *p == 'i') sb_irq = (unsigned) atoi(p + 1);
        else if (*p == 'D' || *p == 'd') sb_dma = (unsigned) atoi(p + 1);
    }
}

static void dsp_write(unsigned char v)
{
    while (inp(sb_base + 0x0C) & 0x80) { /* wait: write-buffer ready */ }
    outp(sb_base + 0x0C, v);
}

/* Reset the DSP and expect the 0xAA ready byte -- the standard SB presence probe. */
static int dsp_reset(void)
{
    int i, t;
    outp(sb_base + 0x06, 1);
    for (i = 0; i < 8; ++i) inp(sb_base + 0x06);       /* ~3 us */
    outp(sb_base + 0x06, 0);
    for (t = 0; t < 4000; ++t)
        if ((inp(sb_base + 0x0E) & 0x80) && inp(sb_base + 0x0A) == 0xAA) return 0;
    return -1;
}

void main(void)
{
    unsigned long n;
    parse_blaster();
    printf("SOUNDCHK: probing Sound Blaster at A%X I%u D%u\r\n", sb_base, sb_irq, sb_dma);
    if (dsp_reset() != 0) {
        printf("  DSP NOT FOUND at %Xh -- the card is not answering.\r\n", sb_base);
        printf("  On a 286 (no PnP BIOS) the AWE32 needs Creative DOS init first\r\n");
        printf("  (CTCM/CTCU or DIAGNOSE) to lock base/IRQ/DMA, then SET BLASTER=...\r\n");
        return;
    }
    printf("  DSP FOUND (reset returned AAh). Playing ~1.5s tone via direct DAC...\r\n");
    dsp_write(0xD1);                                    /* speaker ON */
    for (n = 0; n < 400000UL; ++n) {                   /* square wave, flips every 128 */
        dsp_write(0x10);                               /* direct 8-bit DAC output */
        dsp_write((unsigned char) (((n >> 7) & 1) ? 0xC0 : 0x40));
    }
    dsp_write(0xD3);                                   /* speaker OFF */
    printf("  done. Heard a tone => the AWE32 DAC works (SBPLAY DMA path is next).\r\n");
}
