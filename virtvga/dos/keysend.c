/* KEYSEND.EXE -- DOS keyboard streaming CLIENT (the keys *sender* half).
 *
 * The symmetric counterpart to BOXVIEW (video receiver) / SBPLAY (audio
 * receiver): instead of receiving A/V, KEYSEND captures THIS machine's keyboard
 * and streams it to the host's boxkeys server (TCP :6402) so a remote viewer of
 * the streamed game is actually steering it. Together with BOXVIEW+SBPLAY this
 * makes the receiving box a true thin client: receive A/V, send keyboard.
 *
 * Wire protocol (BXK1, see ../boxkeys/box_keys.h): on connect the server sends a
 * 4-byte 'BXK1' greeting, then we send a stream of 2-byte events --
 *   byte0 = KBD_KEYS enum code (../boxkeys/keymap.py; see keymap_sc.h),
 *   byte1 = flags, bit0 = is_pressed (1=make/press, 0=break/release).
 *
 * --- Why INT 9, not INT 16h ---
 * INT 16h (BIOS keyboard) only reports key PRESSES, never releases -- useless
 * for holding a key to walk/strafe in DOOM. So KEYSEND hooks INT 9 (the hardware
 * keyboard ISR) and reads raw set-1 scancodes straight from port 0x60: a make is
 * `scancode`, a break is `scancode | 0x80`; a leading 0xE0 byte marks the grey/
 * extended keys (arrows E0 48/50/4B/4D, right-Ctrl/Alt, keypad-Enter, the nav
 * block). The ISR decodes (scancode, pressed) and pushes it on a ring buffer,
 * then CHAINS to the original INT 9 so DOS keyboard state (8042 ack, BIOS flags,
 * EOI to the PIC) stays sane -- we never own the hardware, we only observe it.
 * The main loop drains the ring and sends BXK1 frames over mTCP. No network I/O
 * happens in the ISR (same emulation-thread discipline the host uses, but here
 * it is ISR vs main-loop). On exit we RESTORE the original INT 9 vector -- a
 * TSR-style leak here would wedge the keyboard.
 *
 * Local quit key: SCROLL LOCK (set-1 scancode 0x46). Rarely used by DOOM, easy
 * to spot in the ISR. Pressing it sets a quit flag; the main loop then restores
 * INT 9, closes the socket, and exits cleanly.
 *
 * Build:  ./build-keys.sh   (OpenWatcom in Docker; links the mTCP library)
 * Run:    KEYSEND <host> <port>     (defaults 10.0.2.2 6402 = DOSBox slirp host)
 *         needs a packet driver loaded + MTCPCFG set (see keys-send.conf).
 */
#include <stdio.h>
#include <stdlib.h>
#include <dos.h>
#include <i86.h>
#include <conio.h>

#include "mtcp_api.h"
#include "keymap_sc.h"

#define KBD_DATA_PORT  0x60      /* read the raw scancode here */
#define SC_SCROLLLOCK  0x46      /* set-1 make code -> our local quit key */
#define E0_PREFIX      0xE0

#define FLAG_PRESSED   0x01

/* --- ISR -> main-loop ring buffer -----------------------------------------
 * The ISR is the producer, main() the consumer. A power-of-two ring + byte
 * head/tail indices means no locking is needed: the ISR only advances head,
 * main only advances tail, and a single-byte index update is atomic on the
 * 16-bit bus we run on. Each slot is one already-decoded BXK1 event:
 *   ev[0] = KBD_KEYS code, ev[1] = flags (bit0 = pressed).
 * If the ring is full the ISR drops the event (counted) rather than corrupt it. */
#define RING_BITS  7
#define RING_SIZE  (1 << RING_BITS)        /* 128 events */
#define RING_MASK  (RING_SIZE - 1)

static volatile unsigned char ring[RING_SIZE][2];
static volatile unsigned char ring_head = 0;   /* ISR writes */
static volatile unsigned char ring_tail = 0;   /* main reads */
static volatile unsigned long isr_dropped = 0; /* ring-full drops */
static volatile unsigned char want_quit  = 0;  /* Scroll Lock pressed */

/* ISR state: whether the previous byte was the 0xE0 extended prefix. */
static volatile unsigned char ext_pending = 0;

static void (__interrupt __far *old_int9)(void);

/* Hardware keyboard ISR. Reads the scancode, decodes make/break + E0, queues a
 * (code, pressed) event, then chains to the original handler so the BIOS does
 * the 8042 ack + EOI + keyboard-flag bookkeeping exactly as usual. We must read
 * port 0x60 BEFORE chaining? No -- the BIOS reads 0x60 itself; reading it twice
 * is harmless on the AT controller (the data latch holds until the next IRQ),
 * and observing it here does not consume it from the BIOS's point of view in
 * DOSBox. We therefore peek, queue, and chain. */
static void __interrupt __far kbd_isr(void)
{
    unsigned char sc = (unsigned char) inp(KBD_DATA_PORT);

    if (sc == E0_PREFIX) {
        ext_pending = 1;                    /* next byte is an extended key */
    } else {
        const unsigned char is_break = (unsigned char)(sc & 0x80);
        const unsigned char code     = (unsigned char)(sc & 0x7F);
        unsigned char kbd;

        if (ext_pending) {
            ext_pending = 0;
            kbd = kbd_ext[code];
        } else {
            kbd = kbd_main[code];
        }

        /* Local quit: Scroll Lock make (non-extended). */
        if (!is_break && code == SC_SCROLLLOCK)
            want_quit = 1;

        if (kbd != K_NONE) {
            const unsigned char nh = (unsigned char)((ring_head + 1) & RING_MASK);
            if (nh != ring_tail) {          /* room in the ring */
                ring[ring_head][0] = kbd;
                ring[ring_head][1] = is_break ? 0 : FLAG_PRESSED;
                ring_head = nh;
            } else {
                isr_dropped++;              /* full -> drop, never corrupt */
            }
        }
    }

    /* Chain to the BIOS handler (it reads 0x60, acks the 8042, sends EOI). */
    _chain_intr(old_int9);
}

static void hook_int9(void)
{
    old_int9 = _dos_getvect(0x09);
    _dos_setvect(0x09, kbd_isr);
}

static void unhook_int9(void)
{
    if (old_int9)
        _dos_setvect(0x09, old_int9);
}

int main(int argc, char **argv)
{
    const char *host = (argc > 1) ? argv[1] : "10.0.2.2";
    unsigned short port = (unsigned short)((argc > 2) ? atoi(argv[2]) : 6402);
    unsigned char greet[4];
    long sent = 0;
    unsigned long unmapped_seen;

    printf("KEYSEND - DOS keyboard streaming client (BXK1 make/break)\r\n");
    printf("mTCP init... ");
    if (mtcp_init() != 0) { printf("FAILED (packet driver / MTCPCFG?)\r\n"); return 1; }
    printf("ok\r\nconnecting to %s:%u ... ", host, port);
    if (mtcp_connect(host, port) != 0) {
        printf("FAILED (is the boxkeys server up on :%u?)\r\n", port);
        mtcp_shutdown();
        return 2;
    }
    printf("connected.\r\n");

    /* Read the 4-byte BXK1 greeting. Fail HARD if it is wrong/missing -- no
     * silent fallback: a wrong greeting means we are NOT talking to boxkeys. */
    {
        unsigned got = 0;
        unsigned long spins = 0;
        printf("waiting for BXK1 greeting... ");
        while (got < 4) {
            int n;
            mtcp_drain();
            n = mtcp_recv(greet + got, (unsigned short)(4 - got));
            if (n < 0) { printf("FAILED (disconnected before greeting)\r\n");
                         mtcp_close(); mtcp_shutdown(); return 3; }
            if (n > 0) got += (unsigned) n;
            else if (++spins > 2000000ul) {
                printf("FAILED (no greeting -- timed out)\r\n");
                mtcp_close(); mtcp_shutdown(); return 3;
            }
        }
        if (greet[0]!='B'||greet[1]!='X'||greet[2]!='K'||greet[3]!='1') {
            printf("FAILED (bad greeting %02X %02X %02X %02X, expected BXK1)\r\n",
                   greet[0], greet[1], greet[2], greet[3]);
            mtcp_close(); mtcp_shutdown(); return 4;
        }
        printf("ok (BXK1).\r\n");
    }

    printf("Streaming keystrokes. Hold keys for true make/break.\r\n");
    printf("Local quit key: SCROLL LOCK.\r\n");

    hook_int9();

    /* Main loop: pump TCP, drain the ISR ring, send each event as a 2-byte
     * BXK1 frame. We never do network I/O in the ISR. */
    for (;;) {
        unsigned char ev[2];
        int have = 0;

        mtcp_drain();                       /* keep the TCP stack alive */

        /* Drain ONE event per iteration (so we keep pumping TCP between sends);
         * the ring absorbs bursts. */
        if (ring_tail != ring_head) {
            ev[0] = ring[ring_tail][0];
            ev[1] = ring[ring_tail][1];
            ring_tail = (unsigned char)((ring_tail + 1) & RING_MASK);
            have = 1;
        }

        if (have) {
            if (mtcp_send(ev, 2) < 0) {     /* server vanished */
                printf("\r\nsend failed (server gone). stopping.\r\n");
                break;
            }
            sent++;
        }

        if (want_quit) break;
        if (!mtcp_connected()) {
            printf("\r\nconnection closed by server. stopping.\r\n");
            break;
        }
    }

    unhook_int9();                          /* MUST restore before exit */
    mtcp_close();
    mtcp_shutdown();

    unmapped_seen = isr_dropped;
    printf("KEYSEND stopped. sent=%ld events, ring-drops=%lu.\r\n",
           sent, unmapped_seen);
    return 0;
}
