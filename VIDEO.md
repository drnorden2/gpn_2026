# Why the player is blank on the real Compaq Portable III

**Root cause: the player is written for VGA, and the Portable III is not a VGA
machine.** It is a *CGA superset* with a proprietary 640×400 plasma mode
(AT&T 6300 / Olivetti M24-compatible). Every video assumption in `player.c`
is a VGA assumption the hardware doesn't have, so the screen stays blank and
the `-dVIEW` build loops forever writing to nothing — "stuck."

---

## What the player does (wrong for this machine)

| `player.c` does | On a real Portable III |
|---|---|
| `INT 10h, AX=0012h` (VGA 640×480×16) | Mode 12h doesn't exist → BIOS ignores / garbage |
| Writes framebuffer at **A000:0000** | Nothing is mapped at A000 → invisible |
| `outp(0x3C4,2); outp(0x3C5,0x0F)` (VGA Sequencer map mask) | No VGA Sequencer → no-op |
| Linear 80×400 framebuffer | Real layout is **4-way interleaved** |
| `_fmemcpy(A000, fb, 32000)` | Copies into unmapped memory |

DOSBox-staging hid all of this: it *is* a VGA emulator, so it happily honored
mode 12h. The demo proved the **algorithm** (LUT → 1bpp pixels, byte-exact) but
never the **hardware target**. No emulator we have (staging, dosbox-x) emulates
mode 40h — **only 86Box** (which has a Compaq Portable III machine) does.

---

## What the Portable III actually is

- Internal video = **CGA superset**, amber gas-plasma, **640×400×1 (monochrome)**.
- Functionally the **AT&T 6300 / Olivetti M24** 640×400 "hi-res" mode.
- Text mode is 400 lines with **8×16** character cells (our geometry was right).
- **No font ROM** — the 8×8 / 8×16 font lives in a **bank of video RAM**, loaded
  by the BIOS at boot, and can be **mapped in and rewritten** (port 23C6h bit 3).
  → *This contradicts our turn-2 assumption that the font is ROM-only.* See §"Big
  side-finding" below.

### Control registers (seasip / John Elliott)
- **13C6h** — master mode select (CGA / EGA / MDA).
- **23C6h** — graphics control; **bit 0 = 400-line graphics mode**; bit 3 maps
  the character-generator RAM into B8000/B0000.
- **27C6h** — plasma timeout.
- **3DAh** bit 3 — vertical retrace (CGA-compatible; vsync still works).

---

## The correct 640×400 programming

### Set the mode
```
mov ax, 0x0040      ; Compaq/AT&T/Olivetti 640x400 mono graphics
int 0x10
```
(BIOS mode **40h** sets up the controller, plasma timing, and the memory map.
No VGA registers, no Sequencer, no A000.)

> **Unverified for Compaq (web-checked 2026-06-06):** `40h` is the documented
> *Olivetti M24 / AT&T 6300* mode number. The authoritative Compaq source (John
> Elliott / seasip) describes the 640×400 mode being enabled via **port 23C6h
> bit 0** (400-line graphics) through Compaq's proprietary register block
> (13C6h/17C6h/1BC6h/23C6h/27C6h) — it does **not** state a BIOS mode byte. So try
> `INT 10h AX=0040h`, but be ready to drive **23C6h directly**, and **confirm the
> 4-bank order on 86Box** (Compaq is "functionally very similar" to the M24, not
> proven identical). 86Box machine string is likely **"Compaq Portable III 386"**.

### Framebuffer layout — 4 interleaved banks at B800
640×400×1 = **32000 bytes**, split into **4 banks** of 100 lines × 80 bytes:

```
 bank 0 : B800:0000   (lines 0, 4, 8, ...)
 bank 1 : B800:2000   (lines 1, 5, 9, ...)   ( = segment BA00:0000 )
 bank 2 : B800:4000   (lines 2, 6, 10, ...)  ( = segment BC00:0000 )
 bank 3 : B800:6000   (lines 3, 7, 11, ...)  ( = segment BE00:0000 )

 scanline N  ->  segment B800, offset  (N & 3) * 0x2000  +  (N >> 2) * 80
 pixel x in that scanline -> byte (x >> 3), bit (7 - (x & 7))   ; MSB = leftmost
```

This is exactly CGA's even/odd interleave (mode 6) extended from 2 banks to 4.

### Corrected render (replaces the VGA path)
```c
#define VSEG 0xB800
/* lutT[row_in_cell][cell_byte] -> 8px (unchanged) */
static void render_hw(void) {
    int N, cx;
    unsigned char *rl, *src;
    unsigned char far *dst;
    for (N = 0; N < 400; N++) {
        rl  = lutT[N & 15];
        src = frame + (N >> 4) * 80;                       /* cell row */
        dst = MK_FP(VSEG, ((unsigned)(N & 3) << 13)        /* (N&3)*0x2000 */
                          + (unsigned)(N >> 2) * 80);
        for (cx = 0; cx < 80; cx++)
            dst[cx] = rl[src[cx]];                         /* direct to VRAM */
    }
}
```
- **Remove** `set_mode(0x12)` → `set_mode(0x40)`.
- **Remove** `outp(0x3C4,...)` / map-mask entirely (no planes; 1bpp is direct).
- **Remove** the `fb[]` + `_fmemcpy` blit — write straight to B800 banks.
- `vsync()` via `inp(0x3DA)&8` stays valid (CGA retrace bit).
- The LUT/box logic is unchanged; only the *destination addressing* changes
  (interleaved B800 instead of linear A000).

---

## Big side-finding: the font IS reprogrammable

The research overturns our turn-2 pivot. The Portable III has **no font ROM**;
the character generator is **RAM** (port 23C6h bit 3 maps it in to be written).
That means the **original zero-CPU text-mode approach is actually possible**:

- Reprogram the 256 glyphs to the 2×4 box patterns once.
- Then **writing the 2000 box bytes to text VRAM IS the frame** — the hardware
  expands byte→pixels for free. Per-frame CPU ≈ 0, transport-bound only.
- Per `LIMITS.md`, that path is the *fast* one (~50–100+ fps class), not the
  ~6 fps software-expansion path we benchmarked.

So there are now **two viable targets**, both needing real-hardware/86Box checks:
1. **Graphics mode 40h** (above) — works today's pipeline with corrected
   addressing; software LUT expansion (~6 fps class).
2. **Text mode + reprogrammed font** — the original elegant idea, revived;
   near-zero render cost, but needs the font-RAM upload + glyph map proven on
   the real controller.

---

## How to actually verify (DOSBox can't)

1. **86Box**, machine = **Compaq Portable III** (+ the Portable III BIOS ROM,
   on archive.org). This is the only emulator that implements mode 40h and the
   plasma controller. Build the corrected player, run it there.
2. **Real hardware** via PicoMem upload.

Until then, mode-40h output cannot be validated — the DOSBox demo only ever
proved the box/LUT math, never the Portable III video path.

---

## Sources
- Compaq Portable III — Wikipedia
- John Elliott, *Compaq Portable III* — seasip.info/VintagePC/compaq3.html
  (ports 13C6h/23C6h/27C6h, font-in-RAM, 400-line bit)
- "Compaq Portable III / Super CGA graphics mode" — forums.bannister.org
- Olivetti M24 — Wikipedia; "Olivetti/AT&T/Toshiba 640x400 hi-res mode" — vogons.org
  (4 banks at B8000/BA000/BC000/BE000, mode 40h)
- 86Box issue #5011 (Compaq Portable plasma driver) — github.com/86Box/86Box
