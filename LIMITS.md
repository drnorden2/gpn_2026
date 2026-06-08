# Limits of the Approach — How Far Can This Go?

A deep look at the hard ceilings of streaming monochrome video to a **Compaq
Portable III** (12 MHz 80286, 640×400 1bpp gas-plasma) via the box-pixel
approach. Numbers marked *(measured)* come from the `demo/` harness; others are
derived or are order-of-magnitude estimates flagged as such.

---

## 0. What the approach actually is now

Two layers, and it matters to keep them separate:

1. **Display layer** — a **640×400 1-bit framebuffer** (32000 bytes). On the real
   Portable III this is the native plasma VRAM, written linearly. (In the DOSBox
   demo we stand in with VGA mode 12h.)
2. **Wire/format layer** — each frame is sent as a **2000-byte "box-pixel" frame**
   (80×25 cells × 1 byte; each byte = a 2×4 grid of 4×4-pixel boxes). The CPU
   **expands** 2000 → 32000 via a 256-entry LUT.

So the box format is really a **fixed 16:1 lossy compression**: 160×100 effective
resolution, decompressed to 640×400 blocks. Every limit below is a consequence of
the interplay between these two layers and the 286.

---

## 1. Spatial resolution — the 8-bit wall

The original concept is text-mode: one **byte per character cell** drives the
glyph. A cell is 8×16 px. To make sub-pixels you partition the cell into boxes and
let the byte select the pattern. The ceiling is brutal and exact:

- A cell shows **one of 256 patterns** (256 glyph codes / 8-bit byte).
- 256 = 2⁸ → at most **8 independently-toggled boxes** per cell.
- 8 boxes laid out 2-wide × 4-tall (the only split giving ~square boxes and a
  balanced aspect) → **2×4 sub-pixels per cell**.
- 80×25 cells × (2×4) = **160×100**. This is the **hard maximum** for any
  one-byte-per-cell scheme. 3×3=9 boxes would need 512 glyphs; impossible.

**Consequences**
- 160×100 monochrome ≈ recognizable faces, logos, silhouettes; **not** readable
  small text or fine texture. ~16 kbit of picture per frame, full stop.
- Square-ish boxes force the 2×4 split. 4×2 would give 320×50 — wrong aspect.
- The only way past 160×100 is to **stop using the byte-per-cell format** and send
  the full 640×400 1bpp framebuffer (§3/§4) — 16× more data.
- Using the **attribute byte** for more bits doesn't help on a 1-bit plasma
  (fg/bg collapse to on/off).

This 160×100 ceiling is intrinsic and cannot be engineered away within the
text/box paradigm.

---

## 2. The CPU expansion tax — and the font-reprogramming ideal

Here is the single most important architectural fact for this specific machine.

On hardware with a **reprogrammable character generator** (EGA/VGA), the text
approach is almost magical: you load a 256-glyph font once, then **writing the
2000 bytes to text VRAM IS the frame** — the hardware expands byte→pixels for
free. Render cost ≈ *writing 2000 bytes*. Per-frame CPU ≈ 0.

**The Portable III HAS a reprogrammable character generator** (corrected
2026-06-06, web-verified vs John Elliott/seasip): there is **no font ROM** — the
glyphs live in a bank of **video RAM**, mapped in via **port 23C6h bit 3** and
rewritable. So the free hardware-expansion path **is available and is the chosen
architecture** (§8): reprogram the 256 glyphs to the box patterns, stay in text
mode, and a frame is just writing 2000 char bytes (~164 fps, `bench_text.py`).

The numbers below are for the **fallback** — graphics mode 40h with *software* LUT
expansion (2000 → 32000 VRAM bytes/frame), used only if the font-reprogram path
hits a hardware snag. That software expansion is the render bottleneck:

- 32000 byte gather-writes/frame (`dst[cx] = lut[frame[cx]]`).
- *(measured)* optimized C, dosbox-x `cputype=286 cycles≈2000` (≈ a 12 MHz 286):
  **~6 fps** render-only (no transport, no display copy). At cycles 1500/3000:
  ~4.6 / ~9.1 fps. The expansion is **memory-bandwidth-bound** on the 286.
- Hand-assembly (`xlat`-based inner loop, unrolled) is realistically **~2–3×**
  the C — i.e. ~15–25 fps — but DOSBox's cycle model can't measure that
  faithfully; **86Box or real hardware is needed for ground truth.**

**The irony:** full 640×400 1bpp render is actually *cheaper* than box expansion,
because it's a straight `rep movsw` copy (no per-pixel gather) — potentially
50–150 fps of pure copy if VRAM has few wait states. The box format **trades
transport bandwidth for CPU expansion cost.** Which side you want to pay is the
whole design question (§7).

> Bottom line: the byte→pixel expansion is **free here too** — the font is loadable
> RAM — so text mode is the fast path (~164 fps); the software-expansion graphics
> path is only the fallback, and that's where this frame-rate tax applies.

---

## 3. Memory-bandwidth ceiling (the physics floor)

Independent of cleverness, every visible frame requires writing changed pixels to
plasma VRAM. The 286 memory system is the floor:

- 286-12 word write ≈ 2–3 cycles at 0 wait states, more with plasma VRAM wait
  states. A pure `rep movsw` of 32000 bytes (16000 words) ≈ 16000 × ~5c ≈ 80k
  cycles ≈ **~7 ms ≈ ~140 fps** *if* VRAM is fast and we only **copy** (no
  expansion, no transport).
- That 140 fps is the **absolute display-write ceiling** for full frames. Reality
  is far lower because of expansion (§2), transport (§4), and wait states.
- Plasma VRAM wait states (unknown, hardware-specific) could cut this 2–4×.

So even in the best imaginable case (data already in the exact VRAM layout, fast
memory), full-frame refresh tops out around the low-hundreds of fps, and
**realistically tens of fps** once anything else is added.

---

## 4. Transport — NE2000 over PicoMem / Pico W

Frames arrive over an emulated NE2000 (Pico W WiFi → RP2040 → ISA). Ceilings:

- NE2000 nominal = 10 Mbit/s ≈ 1.25 MB/s. But a 286 reads packets by **programmed
  I/O** (`rep insw` from the card buffer + copy). Real DOS/286 NE2000 throughput
  is well under nominal — order **~0.3–0.7 MB/s** *(estimate)*.
- The **PicoMem emulated NE2000** adds its own ceiling: the RP2040 bridging WiFi↔
  ISA is almost certainly **below** a real NE2000's PIO rate. **Unmeasured — this
  is the biggest unknown and must be benchmarked on real hardware.**

Per-frame budgets against a ~0.5 MB/s *(estimate)* 286 NE2000 rate:

| Format | Bytes/frame | Transport-only fps ceiling |
|---|---|---|
| Box 160×100 | 2000 | ~250 fps (irrelevant — render-bound) |
| **Delta + ordered dither** | ~800 *(measured avg)* | ~650 fps (trivial) |
| Full 640×400 1bpp | 32000 | **~15 fps** (transport-bound) |

**Takeaways**
- The box format (2000 B) and especially **delta** (~800 B) make transport a
  non-issue — render is the limit.
- **Full resolution is transport-bound to ~15 fps** even before CPU/plasma costs,
  and that assumes an optimistic NE2000 rate the PicoMem may not reach.

---

## 5. Temporal quality — dithering decides everything

1-bit means **dithering is mandatory** for any tone, and the choice has
outsized, non-obvious consequences:

- **Floyd–Steinberg** *(measured)*: best-looking still, but **temporally
  unstable** — a tiny source change reshuffles error diffusion across the whole
  frame. **~65% of cells change every frame** (max 90%). Result: heavy flicker,
  and **delta encoding is worthless** (1.5×; transport actually *grows* to 194%).
- **Ordered / Bayer 8×8** *(measured)*: deterministic per pixel value, so static
  regions yield **identical** cells frame-to-frame → **~13.5% cells change** (max
  29%). Delta becomes **7.4×**; transport drops to **~41%**. Less flicker.
  Trade-off: slightly worse still quality, visible cross-hatch texture.

This is a genuine limit/lever: **the codec's temporal stability, not its
per-frame quality, governs achievable frame rate on a constrained machine.**
Blue-noise or motion-aware temporal dithering could push further but costs
host-side encode complexity.

Other quality limits: 160×100 chunkiness; no gray (only dithered density);
high-motion content defeats delta regardless of dither (the Matrix close-up still
churns 29% even ordered, vs near-0 for static white-room shots).

---

## 6. Display, VRAM, and double-buffering

- **Tearing**: writing 32000 bytes mid-scan tears. Tear-free needs **double
  buffering**, which needs **2× framebuffer in VRAM** (64000 bytes). Whether the
  Portable III plasma has ≥64 KB VRAM is **the open hardware question** — if only
  32 KB, no page-flip; you mitigate with vblank-timed writes or accept tearing.
- **Delta vs double-buffer don't compose for free**: page-flipping shows the
  *other* buffer, which is one frame stale; applying a delta to only the visible
  buffer fights flipping. You either single-buffer (delta updates visible VRAM,
  small tears) or apply each delta to **both** pages (2× the writes). A real limit
  on combining the two big wins.
- **Plasma refresh** (~60 Hz, hardware-fixed) caps tear-free fps regardless of CPU.
- Gas plasma response is fast (no LCD-style ghosting), so 30–60 fps would display
  cleanly *if* the CPU could produce it.

---

## 7. The trade-off space (you cannot maximize all four)

```
        RESOLUTION ──────────── FRAME RATE
              \                  /
               \                /
            TRANSPORT ──── CPU (286)
```

- **Full 640×400 + high fps** is impossible: transport-bound ~15 fps and plasma
  wait states. Pick lower res or lower fps.
- **Box 160×100**: cheap transport, render-bound (~6 fps C / ~15–25 asm).
- **Delta + ordered**: best for video with static regions — ~7× fewer writes
  *and* bytes — at the cost of FS still-quality and double-buffer composition.
- **Font-reprogrammable hardware collapses the CPU axis entirely** (expansion free)
  — and the Portable III **can** (font in RAM, §2), so in text mode CPU leaves the
  triangle; only the graphics-mode software-expand fallback keeps CPU on it.

---

## 8. Realistic operating points

| Mode | Resolution | Limit | Realistic fps on Portable III |
|---|---|---|---|
| Graphics 40h, software expand C | 160×100 | CPU expand | **~6** |
| Graphics 40h, software expand asm | 160×100 | CPU expand | ~15–25 *(needs 86Box)* |
| Graphics 40h, ordered + delta | 160×100 | CPU (changed cells) | ~20–40 low-motion |
| **TEXT MODE + reprogrammed font** | 160×100 | **NOT CPU** | **~164 fps render** *(measured, dosbox-x 286)* → capped only by plasma refresh (~60) + transport |

> **2026-06-06 update — the defining limit is gone.** The Portable III font is
> reprogrammable (RAM, port 23C6h), so we **stay in text mode and reload the
> font** to the 256 box glyphs. The hardware then expands byte→pixels for free:
> a frame = writing **2000 char bytes**. Measured **163.6 fps** render on an
> emulated 286 (`bench_text.py`) vs 6.1 fps for graphics-mode software expand —
> **~27×**. CPU is no longer the bottleneck; the ceiling moves to **plasma
> refresh (~60 Hz)** and **NE2000 transport** (both far above need). This is the
> chosen architecture.

**Recommended target for the Portable III:** box 160×100 + **ordered dither +
delta + asm expand**, single-buffered with vblank-timed cell writes → a plausible
**~20–30 fps of recognizable monochrome video** for typical (not extreme-motion)
content. High-motion full-screen action drops toward ~10 fps.

---

## 9. Hard ceilings — what they are and what would break them

| Ceiling | Value | Only way past it |
|---|---|---|
| Spatial (box/text) | **160×100** | Abandon byte-per-cell → full 1bpp (16× data) |
| Per-frame info (box) | **2000 B / 16 kbit** | Same as above |
| CPU expand (graphics fallback) | **~6 fps C, ~15–25 asm** | Loadable font — **available here** (text mode → ~164 fps) — or faster CPU |
| Full-frame display write | **~140 fps** (fast VRAM, copy-only) | Faster bus/CPU |
| Transport, full-res | **~15 fps** | Compression/delta, or faster NIC |
| Transport, delta | effectively unbounded | — |
| Tear-free fps | **plasma refresh ~60 Hz** | Hardware |
| Double-buffer | needs **≥64 KB VRAM** | Hardware (unknown) |

**Corrected (2026-06-06):** earlier text called the software-expansion tax "the
defining limit," assuming the font was ROM. It isn't — the font is **RAM** (§2), so
the **text-mode path expands byte→pixels in hardware for free** (~164 fps). The real
remaining ceilings are the **160×100 spatial wall** (byte-per-cell) and
**transport / plasma refresh** — both far above need for the text path. Ordered-
dither delta still helps the graphics-mode *software-expand fallback*, but it is no
longer the defining lever.

---

## 10. Open measurements needed for certainty

1. **86Box / real Portable III** fps for the asm expand path (DOSBox can't model
   286 string-op timing).
2. **PicoMem emulated-NE2000 real throughput** on a 286 (the transport ceiling).
3. **Portable III plasma VRAM size** (double-buffer feasibility) and **wait
   states** (write-bandwidth reality).
4. Ordered-dither **delta change-rate on representative content** (not just this
   high-motion clip — static UIs/dashboards would be far lower).
