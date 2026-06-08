# Concept — Half-glyph scheme for live streaming receiver

**Status: ⏳ Not yet implemented.** The half-font / inverse-video idea is already
proven and implemented for the offline `.CAP` path (`demo/caption/halffont.py`,
`demo/textplayer.c`). This document covers porting the same scheme to the live
streaming receiver (`virtvga/dos/boxview.c`, `boxall.c`). See
`concepts/half-font-inversion.md` for the underlying math.

---

## The one-line version

Instead of uploading all 256 box glyphs (overwriting every ROM character), upload
only the **128 canonical** ones at slots 128–255. Slots 0–127 stay the **ROM ASCII
font**. The receiver maps `pattern → (glyph, attr)` in the hot render loop (two
table lookups per cell). Result: half the font upload, no font-swap dance on `G→T`
transitions, and a path to live captions over the stream without a new protocol.

---

## Why it fits the live streaming context

### 1. Font upload cost is halved — matters on the Compaq

Current `'G'` path: `use_box_font()` uploads **256 × 16 = 4096 bytes** through the
23C6h char-gen RAM port (byte-by-byte, slow I/O on a 286). Half-font: **128 × 16 =
2048 bytes**. Because `use_box_font()` is called on every `G` frame that follows a
non-`G` (i.e. every time the DOOM menu or a `'T'` frame transitions back to
graphics), this matters in practice.

### 2. `G → T` transition costs nothing

Today: the only reason `use_rom_font()` must restore all 256 ROM glyphs on a `'T'`
frame is that `use_box_font()` overwrote them. Under the half-font scheme, slots
0–127 were **never touched**, so a `'T'` frame after a `'G'` frame needs **no font
swap at all** — just write the text page directly. Only an `'S' → 'T'` transition
still needs a ROM restore (shaded mode keeps all 256 box glyphs).

For a DOOM stream this is almost every transition (DOOM is graphics-mode; the menu
and occasional console are `'T'`). Removing the G→T font swap eliminates an
observable stutter on the plasma.

### 3. Enables a live `'C'` (captioned) frame kind

Once 0–127 are ROM, the receiver can accept a **4000-byte char+attr frame** that
mixes box-glyph cells (char 128–255 + attr 0x07/0x70) with real ASCII cells (char
0–127 + attr 0x07). This is byte-identical to the offline `.CAP` format and needs
no font change — just render it with `show_text()` while the half-font is loaded.

A `'C'` frame from the host can carry: a health/ammo readout composited into the
bottom row, a live FPS counter, a game-state caption, or anything a host-side Python
script injects into the frame before sending. The Compaq renders it correctly without
knowing anything about the overlay structure.

---

## What changes

### A. `boxview.c` and `boxall.c` — font builder

**`build_box_font()`** currently builds all 256 glyphs. Change: build only the 128
**canonical** glyphs (canon = `min(n, 255-n)`, in 0–127) and place them at
**slots 128–255**. Leave slots 0–127 untouched.

```c
/* Before: n in 0..255 */
for (n = 0; n < 256; n++) …  boxfont[n * 16 + r] = …;

/* After: only the canonical 128, stored at slots 128..255 */
for (c = 0; c < 128; c++) {
    int n = c;   /* canon is c itself (c < 128, so min(c, 255-c) == c) */
    for (r = 0; r < 16; r++)
        boxfont[(128 + c) * 16 + r] = /* same bit formula as before */;
}
```

The glyph table shrinks from 256×16 to 128×16 bytes (or keep the same array size
but only populate the upper half — no struct change needed if you keep
`boxfont[256*16]` and just only write `[128*16 .. 256*16)`).

### B. Font upload functions

**VGA path (`vga_load_font`)**: write only slots 128–255 (loop `c = 128; c < 256`).
Slot 0–127 in plane 2 keep the values from the last INT 10h mode set = ROM font.

**CPQ path (`cpq_load_font` with 23C6h)**: map in char-gen RAM, write only the upper
half (`i = 128*16 .. 256*16 - 1`), unmap. Slots 0–127 retain the BIOS ROM font
(undisturbed since the last mode reset). This also means `romfont[]` and the
save/restore dance can be dropped from the `-dCPQ` build — we never overwrite what
we want to keep.

### C. `show_graphics()` — per-frame render

This is the hot path. Two 256-entry LUTs built once (same as `halffont.py`):

```c
/* build once alongside build_box_font() */
static unsigned char GLYPH[256];  /* pattern -> char code (128..255) */
static unsigned char ATTR[256];   /* pattern -> attr (0x07 or 0x70)  */
/* ...fill: GLYPH[p] = 128 + min(p, 255-p);
            ATTR[p]  = (p < 128) ? 0x07 : 0x70; */
```

```c
static void show_graphics(const unsigned char *page)
{
    unsigned char far *v = (unsigned char far *) MK_FP(TSEG, 0);
    unsigned i;
    for (i = 0; i < CELLS; i++) {
        v[i << 1]       = GLYPH[page[i]];
        v[(i << 1) + 1] = ATTR[page[i]];
    }
}
```

Per-frame write count stays **4000 bytes** (same as before — the attr write was
already there, just fixed). CPU cost: two extra array lookups per cell (~2000
cycles total at 1 cycle/lookup on a 286). Negligible vs the 4000-byte bus write.

### D. `render_frame()` / frame dispatch — `G → T` fast path

```c
if (kind == KIND_G) {
    use_box_font(); set_half_intensity(0); show_graphics(netbuf);
} else if (kind == KIND_S) {
    use_box_font(); set_half_intensity(1); show_charattr(netbuf, len);
} else if (kind == KIND_T) {
    /* With half-font: ROM already live in 0-127 after a G frame. */
    /* Still need restore after S (S keeps full glyph set). */
    if (font_state != FONT_ROM && font_state != FONT_HALF)
        use_rom_font();           /* S->T: restore ROM 0..127 */
    /* After G (FONT_HALF), 0-127 already ROM: skip the upload. */
    set_half_intensity(0); show_charattr(netbuf, len);
} else if (kind == KIND_C) {     /* NEW: captioned */
    use_box_font(); set_half_intensity(0); show_charattr(netbuf, len);
}
```

Add `FONT_HALF` state alongside `FONT_BOX` / `FONT_ROM` to track that the active
font is "upper-128 box + lower-128 ROM" (distinct from full-256-box `FONT_BOX` used
by shaded mode).

### E. Host sender (`box_stream.cpp` + `box_proto.h`) — minimal change

**`'G'` frames are unchanged.** They stay 2000-byte raw patterns. The mapping is
entirely in the receiver — no protocol bump needed.

**New `KIND_C = 'C'`** in `box_proto.h`:
```cpp
constexpr char KindCaption = 'C';
```

The host emits a `'C'` frame when it wants to overlay text. The frame is
4000-byte char+attr using `halffont.py::pattern_to_cell()` for box cells and plain
`(ascii_code, 0x07)` for text cells. This can be generated by a Python script
sitting between the encoder and the sender — no C++ change in `box_stream.cpp`
required for a prototype (just expose a `broadcast_captioned` hook or generate the
4000-byte blob from Python and inject via the existing `send_frame_raw` path).

---

## What does NOT change

| Component | Reason |
|---|---|
| Wire protocol `'G'` frame (2000 bytes) | Mapping is receiver-side only |
| `'S'` shaded frames and `show_charattr` | Shaded keeps full-256 glyph set; no conflict |
| `box_encode.cpp` / `boxlib.pack` | Stay pattern-native (0..255) |
| `boxclient.py` Mac client | Decodes patterns to pixels, unaware of font layout |
| `box_proto.h` UDP framing | No change; `'C'` just adds a constant |

---

## Tradeoffs and risks

| Tradeoff | Note |
|---|---|
| `FONT_BOX` (shaded `'S'`) still full 256 | S mode overwrites 0–127 with box glyphs; `S→T` still needs a full ROM restore. Accepted — shaded can't use inversion anyway (attr byte is spent on level). |
| `attr 0x70` inverse-video on real plasma | Needs `INVTEST.EXE` verification (does a background-colour cell light amber in normal text mode?). Fallback: emit only patterns `< 128` from the host (trivially achievable by clipping, at the cost of losing mostly-lit cells). |
| `'C'` frame generation on host | First prototype can be pure Python (inject a status line into the existing 2000-byte pattern frame before packing to 4000 bytes). No C++ change required. |
| 23C6h "ROM stays live" assumption | Needs one hardware check: after a mode set + `cpq_load_font` to upper 128 only, do chars 0–127 display ROM glyphs correctly? The CALIB harness can probe this in one shot. |

---

## Implementation order

1. **Build `GLYPH[]` / `ATTR[]` LUTs** in `build_box_font()` (alongside the glyph
   builder). Add `FONT_HALF` state. ~20 lines.
2. **Change `show_graphics()`** to use the LUTs. 2 lines.
3. **Change font upload** to write only slots 128–255. Validate in DOSBox (ROM chars
   0–127 readable between frames?).
4. **Add `FONT_HALF` to `render_frame()` dispatch** to skip the G→T font swap.
5. **Add `KIND_C = 'C'`** to `box_proto.h` and handle it in `render_frame()` as
   `show_charattr` with `FONT_HALF`.
6. **Python proof-of-concept `'C'` injector** — script that takes a live `'G'` frame,
   converts it to `pattern_to_cell()` char+attr, overlays `AMMO: 50  HEALTH: 67` on
   row 24, and sends it as a `'C'` frame. No C++ changes to the sender needed.
7. **Hardware check** (23C6h + `INVTEST`) before declaring the Compaq path sound.
