/* MODECYC.EXE -- deterministic TEXT -> GRAPHICS -> TEXT mode visitor.
 *
 * Used by the mode-aware streaming verification (virtvga). It exercises the
 * exact transition the user's rule is about, with no human input:
 *   1. stays at the 80x25 text prompt for a moment (TEXT frames)
 *   2. sets VGA mode 13h and draws a known pattern (GRAPHICS frames)
 *   3. returns to text mode 3 and prints a marker (TEXT frames again)
 *
 * The graphics->text step is what proves the receiver restores its font.
 */
#include <i86.h>
#include <stdio.h>

static void set_mode(unsigned m) { union REGS r; r.x.ax = m; int86(0x10, &r, &r); }

static unsigned long ticks(void) { return *(unsigned long far *) MK_FP(0x40, 0x6C); }
static void hold(unsigned long n) { unsigned long s = ticks(); while (ticks() - s < n) ; }

int main(void)
{
    unsigned char far *vid;
    unsigned i;

    /* Phase 1: text prompt with a marker (TEXT capture path). */
    printf("MODECYC: TEXT PHASE ONE MARKER_A\r\n");
    hold(54);                       /* ~3 s at 18.2 Hz */

    /* Phase 2: graphics mode 13h, draw a gradient + diagonal (GRAPHICS path). */
    set_mode(0x0013);
    vid = (unsigned char far *) MK_FP(0xA000, 0);
    for (i = 0; i < 64000U; i++)
        vid[i] = (unsigned char)((i >> 6) ^ i);   /* busy, set/clear mix */
    hold(72);                       /* ~4 s of graphics frames */

    /* Phase 3: back to text, second marker (graphics->text transition). */
    set_mode(0x0003);
    printf("MODECYC: TEXT PHASE TWO MARKER_B\r\n");
    hold(90);                       /* ~5 s so the probe sees TEXT again */
    return 0;
}
