# Text-Mode Video Streaming via Custom Font Sub-Pixels

**Status:** Concept / design sketch (pre-prototype)
**Target machine:** **Compaq Portable III**, Intel **80286** (12 MHz), 640×400 gas-plasma display, **PicoMem** ISA card for WiFi/NE2000.
**Date:** 2026-06-06

> **Rendering decision (2026-06-06):** The Portable III's internal video is
> CGA/MDA-class — its text font lives in **ROM and cannot be reprogrammed**.
> So we **cannot** use the original "redefine the font, character byte renders
> itself" mechanism. Instead we keep the **exact same 2000-byte wire format and
>160×100 box aesthetic**, but expand each byte into its 8-box pattern **in
> software** via a 256-entry lookup table, blitted into the **640×400 graphics
> framebuffer**. See §1a. Everything downstream (protocol, encoder, resolution
> math) is unchanged.

---

## 1. The core idea

Turn 80×25 **text mode** into a **160×100 monochrome framebuffer** by abusing the
character generator (font) as a sub-pixel lookup table.

A text-mode character cell is **8 pixels wide × 16 pixels tall**. We divide each
cell into a **2 × 4 grid of "boxes," where each box is 4×4 pixels**:

```
  cell = 8 x 16 px            boxes = 2 wide x 4 tall, each 4x4 px
  +---------------+           +-------+-------+
  |               |           | bit0  | bit1  |   row 0  (px y 0..3)
  |               |    -->    +-------+-------+
  |               |           | bit2  | bit3  |   row 1  (px y 4..7)
  |               |           +-------+-------+
  |               |           | bit4  | bit5  |   row 2  (px y 8..11)
  |               |           +-------+-------+
  |               |           | bit6  | bit7  |   row 3  (px y 12..15)
  +---------------+           +-------+-------+
                              (each box = 4x4 px, fully on or off)
```

- 2 × 4 = **8 boxes**, each on or off → **2⁸ = 256 distinct patterns**.
- We **redefine all 256 glyphs** in the font so that **glyph code *N* renders
  exactly the 8-box pattern whose bits equal *N***.
- Consequence: **the character byte IS the pixel data.** To draw, you don't
  "print text" — you write a byte 0–255 into a screen cell and the box pattern
  appears. No attribute logic, no lookup at draw time.

This is the same family as Teletext/semigraphics and Unicode "octants" (2×4
block elements): one byte ↔ one cell ↔ 8 sub-pixels, with zero encoding
overhead on the wire.

### 1a. How the byte becomes pixels (software LUT, not font ROM)

The Portable III plasma can't reprogram its text font, so we do the byte→box
expansion **on the 286** instead of in the character generator:

- Precompute a **256-entry lookup table** in RAM. Entry *N* = the **8×16-pixel
  bitmap** of the 8-box pattern whose bits equal *N* (each box = a 4×4 block of
  set/clear pixels). 256 × 16 bytes = **4 KB table**, built once at startup.
- Run the Portable III **640×400 mono graphics mode**.
- Per frame: for each of the 2000 cells, look up its byte and **blit the 16-byte
  block** to the cell's spot in the graphics framebuffer (cell *x,y* → byte
  offset; 8 px = 1 byte wide × 16 rows).
- Cost: ~2000 × 16 = **~32 KB of table-driven writes per frame** — easy for a
  12 MHz 286, and `rep movs`-friendly since each block is 16 contiguous bytes
  per scanline-stride.

The wire format, the 160×100 box look, and all the math below are **unchanged**;
only the expansion mechanism moved from ROM to a CPU loop.

### Resolution math (why it all lines up)

| Quantity | Value |
|---|---|
| Text grid | 80 cols × 25 rows = **2000 cells** |
| Sub-pixels per cell | 2 wide × 4 tall |
| Screen sub-pixel resolution | (80×2) × (25×4) = **160 × 100** |
| Bytes per frame (character codes only) | **2000 bytes** |

The 2000-byte payload that PicoMem delivers is, verbatim, the 2000 character
codes for the screen. No transform on the wire.

---

## 2. Why this is cheap on the target CPU

In text mode, video RAM is 2 bytes per cell: **[character][attribute]**.

- **Attributes are written once** (e.g. white-on-black for all 2000 cells) at
  startup and never touched again.
- Each frame only updates the **2000 character bytes** (every other byte of the
  page). That's the entire per-frame draw cost: a 2000-byte copy into VRAM.
- No per-pixel math, no bit-shuffling on the client — the sender already shaped
  the bytes. The 286/8088 just `rep movs` them in.

---

## 3. Double buffering (tear-free) — depends on VRAM size

In graphics mode we lose text mode's free page-flip, so tear-free display now
hinges on **how much video RAM the Portable III has**:

- **≥ 64 KB (two 640×400 buffers):** true double buffering. Render the next
  frame into the off-screen buffer, then **flip via the 6845 CRTC start-address
  registers (R12/R13)** — takes effect at the next refresh → **no tearing**.
  This is exactly the "buffered mode... switch once finished" you wanted.
- **32 KB (one 640×400 buffer):** single buffer. Mitigate tearing by writing
  during **vertical blank** and/or sending only **delta cells** (changed bytes),
  keeping per-frame writes small enough to land within one vblank.

> A 640×400 mono frame is 640 × 400 / 8 = **32 KB**. Confirming the card's VRAM
> size is the gating fact for tear-free output — see Open Questions.
>
> Fallback at lower res: **640×200** mono is 16 KB, so 32 KB VRAM would allow
> double-buffering there. The 160×100 boxes still fit (each box 4×2 px instead
> of 4×4), trading vertical sharpness for guaranteed tear-free flip.

---

## 4. Transport: PicoMem → NE2000 → DOS app

```
 [ Host / encoder ]                          [ Vintage PC ]
        |                                          |
   shape frames to                          PicoMem card (ISA)
   2000-byte payloads                        - WiFi uplink
        |                                     - emulates NE2000 ("network 2000")
        |   Wi-Fi                                  |  ISA bus / packet I/O
        +========================================> |
                                                    v
                                        DOS receiver app (packet driver)
                                                    |
                                          write 2000 bytes -> off-screen page
                                                    |
                                              page-flip -> display
```

- **PicoMem** provides WiFi and exposes it to DOS as an **emulated NE2000**
  ("network two-thousand") Ethernet card.
- A small **DOS receiver** talks to the NE2000 (via a packet driver or direct
  port I/O), reassembles each frame's 2000 bytes, writes them to the off-screen
  text page, and flips.
- A **generic data-transfer channel** is the goal — the same path can carry
  fonts, control messages, etc., not just frames.

### Wire protocol (first cut)

A frame is bigger than one Ethernet payload (~1500 bytes), so a frame = a few
packets. Minimal header per packet:

```
 magic (2)  | frame_seq (2) | packet_idx (1) | packet_count (1) | flags (1) | data...
```

- `flags`: bit0 = last-packet-of-frame (triggers the page flip), bit1 = keyframe.
- `frame_seq` lets the client drop a stale/incomplete frame and keep the last
  good one on screen (no torn output).
- Future: simple delta/RLE encoding (only changed cells) to cut bandwidth.

### Rough bandwidth

2000 bytes/frame raw:
- 10 fps → ~20 KB/s
- 30 fps → ~60 KB/s

NE2000 is 10 Mbit (~1.25 MB/s) on paper; the real ceiling is ISA + CPU-polled
packet reads on an ~8 MHz machine. Raw full frames should reach a usable rate;
delta encoding buys headroom. **Needs measurement, not estimation.**

---

## 5. Host-side encoder

Pipeline to turn any monochrome source into a 2000-byte payload:

1. Take/produce a **160×100 monochrome** image (threshold/dither from any video
   frame; ordered or error-diffusion dithering recommended).
2. For each of the 2000 cells, sample its **2×4 box region** and pack the 8
   on/off boxes into one byte (bit order matching the font definition in §1).
3. Emit 2000 bytes; packetize per §4.
4. (Optional) diff against the previously sent frame for delta mode.

The **font itself** is generated once from the same bit convention and uploaded
to the card's character generator at startup.

---

## 5b. Prototype status (2026-06-06)

Rendering pipeline **proven end-to-end in DOSBox** — see `demo/`:

- **NASM demo** (`run_demo.py`): VGA mode 13h, 320×200, byte-exact verified.
- **C demo** (`run_c.py`): the real architecture — Open Watcom 16-bit (`wcc -2`,
  286-legal), 256-entry LUT, **640×400 1bpp framebuffer (32000 bytes)** matching
  the Portable III VRAM layout, verified **byte-for-byte (32000/32000)** against
  an independent reference. Also proven on a real dithered photo (Floyd–Steinberg).
  CPU caveat: dosbox-staging emulates **386+**, not a true 286 — the render is
  286-legal and pixel-identical across CPU tiers, but genuine 286 CPU testing
  needs **dosbox-x (`cputype=286`) or 86Box**. `--view` holds the window open.

Locked: bit order `bit = row*2 + col`; each cell is exactly 1 byte (8px) wide so
byte column == cell column; toolchain NASM + Open Watcom + DOSBox Staging.

Still open: double buffering (VRAM-size dependent, §3), NE2000 transport (§4),
dithered real-image input.

## 6. Prototype path: DOSBox first

The entire system can be **emulated in DOSBox** before touching real hardware:

- DOSBox emulates EGA/VGA text mode with a **reprogrammable font** → validate the
  256-glyph sub-pixel font and the byte-to-box mapping visually.
- DOSBox emulates an **NE2000** card with a real network backend → validate the
  receiver app, packet reassembly, and page-flip double buffering end-to-end.
- Only the **PicoMem WiFi↔NE2000 bridge** is hardware-specific; in DOSBox it's
  just the built-in NE2000 talking to the host encoder over a socket.

Suggested milestones:
1. **Font tool** → generate + load the 256-pattern font; manually poke bytes,
   eyeball that code N shows pattern N.
2. **Static image** → encoder produces one 2000-byte frame; client writes it to
   page 0; confirm a recognizable 160×100 picture.
3. **Double buffer** → off-screen page + flip; confirm no tearing on updates.
4. **Network** → NE2000 receive path in DOSBox; stream frames from host encoder.
5. **Rate + delta** → measure fps; add delta encoding; push the framerate.
6. **Real hardware** → PicoMem on the actual machine; re-measure.

---

## 7. Open questions / assumptions to confirm

- **RESOLVED — target machine:** Compaq Portable III, 80286, 640×400 plasma,
  PicoMem. The 640×400 plasma in 80×25 text gives exactly 8×16 cells, so the
  geometry math holds. ✓
- **RESOLVED — font not reprogrammable:** internal video is CGA/MDA-class, font
  in ROM. We use the **software-LUT graphics-mode** path (§1a) instead. ✓
- **★ Video RAM size (gating fact).** 64 KB → tear-free double-buffer at
  640×400; 32 KB → single buffer (vblank + delta) or double-buffer at 640×200.
  Confirm via 86Box's Portable III profile or the unit's spec.
- **640×400 graphics mode access.** Confirm the Portable III exposes a linear
  640×400 mono graphics mode to software (Compaq "advanced" video), and its
  VRAM aperture / 6845 start-address behavior for page flipping.
- **RESOLVED — uplink:** PicoMem uses **Pico W onboard WiFi** → NE2000 → DOS,
  as in §4. (USB is power/flashing, not the data path.) ✓
- **Aspect ratio.** 4×4 boxes are square in pixels, but plasma pixels aren't
  square; 160×100 may look stretched unless corrected in the encoder.
- **PicoMem NE2000 throughput** on the 286 — the real fps ceiling.
- **"265" → 256** assumed (full 8-bit space). Confirm.

---

## 8. One-paragraph summary

Redefine the text-mode font so each of the 256 glyphs is a unique 2×4 grid of
4×4-pixel boxes — making every character byte a direct 8-sub-pixel value. An
80×25 screen then becomes a 160×100 monochrome framebuffer whose pixel data is
exactly 2000 character bytes. PicoMem bridges WiFi to an emulated NE2000 card;
a DOS receiver drops each 2000-byte frame into an off-screen text page and
page-flips for tear-free, buffered display. Prototype end-to-end in DOSBox
(reprogrammable font + emulated NE2000), then move to the real machine.
