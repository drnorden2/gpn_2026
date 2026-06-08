# Concept — Half-font + inverse-video: 128 glyphs cover all 256 box patterns

**Status: ✅ IMPLEMENTED for the captioned `.CAP` path (encoder + `textplayer.c` + Mac
preview, verified in DOSBox). ⏳ One on-plasma check remains — does the panel light a
background colour (`attr 0x70`) in NORMAL text mode? — covered by `demo/invtest.c`. See
"Implemented" at the bottom.**

## The idea (in one line)

A box-pixel cell has only **2 colours** (lit / unlit), so a pattern and its **bitwise
complement** are just **fg/bg swapped**. In text mode the attribute byte already chooses
fg/bg, so **one glyph displayed two ways = two patterns**. We therefore need only **128
glyphs** to render all **256** patterns — freeing the other **128 character codes for real
text**, so text and box-graphics coexist on screen at once.

> "Empty space becomes the full image by inversion." Exactly — `~0x00 == 0xFF`.

## Why it's an *exact* fit (the math)

- A cell = 2-wide × 4-tall = **8 sub-pixels** → `2^8 = 256` patterns (today's full font/LUT).
- Pattern `N` and `~N = 255 - N` are visual inverses (every lit box becomes unlit and vice
  versa). Displaying glyph `G` with **normal** attribute shows `P`; with **inverse-video**
  attribute (fg↔bg) shows `~P`. Same glyph, free complement.
- The pairs `{N, 255-N}` partition all 256 patterns into **128 disjoint pairs** (no pattern is
  its own complement — `N = 255-N` ⇒ `2N = 255`, impossible). Since 255 is **odd**, exactly
  **one member of each pair lies in `0..127`**.
- ⇒ Pick the `0..127` member as the **canonical glyph**, store it at font slot **`128 + p`**.
  128 glyphs in slots **128..255**. Slots **0..127 stay the ROM ASCII font** → text is live.

This is the whole trick: the bit we "spend" to halve the glyph count is the **attribute
byte's fg/bg-swap bit**, which a 2-colour display has spare anyway.

## The mapping (do it in the PLAYER, not the file format)

**Decision: the wire/file format does NOT change.** `boxlib.pack()` stays the single source
of truth and keeps emitting raw **2000-byte pattern frames** (`pattern ∈ 0..255`). The
`pattern → (glyph, attr)` translation is a presentation detail that lives in the **player's
per-frame blit**, via two 256-entry lookup tables built once:

```
CANON[p]  = (p < 128) ? p : (255 - p)         /* the 0..127 representative   */
GLYPH[p]  = CANON[p] | 0x80                    /* its slot, always 128..255   */
ATTR[p]   = (p < 128) ? A_NORMAL : A_INVERSE   /* normal vs fg/bg-swapped     */
```

- Mono (non-shaded): `A_NORMAL = 0x07` (amber on black), `A_INVERSE = 0x70` (black on amber).
  **`0x70` does not set bit 7** (blink bit), so it is blink-safe — no `disable_blink` needed.
- Per cell the player writes **`GLYPH[p]` to the char byte and `ATTR[p]` to the attr byte.**

Why map in the player, not bake into the file:
- Keeps `boxlib`/`convert`/all `encode_*.py`/the showcase pipeline **untouched** — they stay
  pattern-native (the project's single-source-of-truth rule).
- Keeps `.MON`/`'G'` frames **backward-compatible** 2000-byte pattern data.
- The transform is two array indexes in the hot loop — negligible CPU, big simplicity win.

## What we GAIN

1. **Text + box-graphics coexist** (the real prize). Today the box font overwrites all 256
   ROM glyphs, so during playback there is **no readable text** — that's why `textplayer.c`
   saves/restores `saved_font` just to draw the menu, and why `BOXVIEW` swaps the ROM font
   back on every `'T'` frame. With `0..127` left as ROM text you get a **live OSD / status
   line / HUD / menu over the image**, and the graphics↔text font-swap dance largely goes away.
2. **Half the font-RAM upload** — 128×16 = **2048 bytes** instead of 4096 (matters on the real
   Compaq, where glyphs go up byte-by-byte through the **23C6h** char-gen RAM).
3. **Half the glyph slots reclaimed** for anything else (box-drawing chars, icons, more text).

## What it COSTS (no soft-pedalling)

**Mono's char-only fast path doubles its per-frame VRAM write: 2000 → 4000 bytes.**

Today mono pre-initialises every attribute to `0x07` **once** (`init_attrs`) and `show_frame`
writes **only the char byte** (`v[i<<1] = frame[i]`) — 2000 writes, that's the speed story.
Under inversion, **which cells need inverse-video changes every frame** (any cell whose pattern
≥ 128), so the attribute byte is no longer frame-invariant and **must be written every frame
too**. There is no way around this for arbitrary content (constraining frames to patterns
`0..127` only would forbid mostly-lit cells — unacceptable for real images).

- This makes mono cost the **same as the already-accepted shaded path** (`show_full`, 4000 B),
  so it's not new territory — but it roughly **halves the write-bound fps ceiling** vs today's
  char-only mono. Expect the `~164 fps` emulated figure to move toward the shaded figure.
- **Mitigation / framing:** inversion is **opt-in**, for *mixed text+graphics*. For a **pure
  full-screen movie with no text**, keep the **legacy full-256-glyph, char-only 2000-byte
  path** (fastest). Both layouts can ship; pick per use case. Delta/dirty-cell updates (only
  changed cells) also blunt the 2× — you still write 2 bytes per *changed* cell.

## The SHADED conflict (a real limitation)

The shaded path (`'S'` frames, `encode_shaded.py`/`shade.py`/`render.py`) **already spends the
attribute byte on per-cell amber level** (`0x00/0x07/0x0F` + 23C6h half-intensity, bit 3 =
dim). Inverse-video **also** needs the attribute byte (fg↔bg swap). **They collide on the same
byte** and don't cleanly compose — inverting a shaded cell would clobber its level semantics.

⇒ **Inversion is a 1-bit (mono) technique.** The shaded path can't reclaim text slots this way;
it keeps consuming the full glyph set. **Text+shaded coexistence is NOT available** via this
trick (would need a different mechanism, e.g. reserving screen rows for text in ROM-font runs).

## Where it applies — the change map

Grounded in the current tree. Text mode = font-based (inversion applies). Graphics mode =
pixel-LUT (no font, no attribute → **unaffected**).

### (1) Rendering — font/glyph builders + upload  *(change)*
Build **128** glyphs into slots **128..255**; **do not touch 0..127** (load/keep ROM ASCII).
Upload only the upper 128 (e.g. `INT 10h AX=1110h` with `CX=128`, char-offset `128`; or write
only the upper half of 23C6h char-gen RAM). The `saved_font`/ROM-restore swap can be retired
for menus/OSD since text stays live.

| File | Fn | Today | Change |
|---|---|---|---|
| `demo/textplayer.c` | `build_font` (43–53), `load_font` (55–68), 23C6h `font_io` (77–85) | 256 glyphs, full upload | 128 glyphs @128–255; upload upper half only; keep ROM 0–127 |
| `demo/playcpq.c` | `build_font`, `load_font_cpq` | 256 glyphs via 23C6h | same |
| `virtvga/dos/boxview.c` | `build_box_font` (~85–95) + plane-2/`AX=1110h` upload | 256 glyphs | 128 @128–255; keep ROM live (drop the on-`'T'` ROM-restore for box+text mixing) |
| `demo/calib.c` | `build_font` | probe, 256 | optional — leave as-is (calibration tool) |
| `demo/shade.c` | `build_font` | 256, shaded demo | **no change** — shaded keeps full set (see conflict) |

### (2) Playbacks — per-frame VRAM write  *(change)*
Replace "write pattern byte as char, attr fixed" with "write `GLYPH[p]` **and** `ATTR[p]`".

| File | Fn | Today | Change |
|---|---|---|---|
| `demo/textplayer.c` | `init_attrs` (114–119), `show_frame` (121–126) | char-only 2000 B, attr pre-set 0x07 | write char+attr 4000 B via `GLYPH[]`/`ATTR[]`; drop `init_attrs` |
| `demo/playcpq.c` | `blit` (69–74) | `v[i*2]=frame[i]; attr=0x07` | `v[i*2]=GLYPH[p]; v[i*2+1]=ATTR[p]` |
| `virtvga/dos/boxview.c` | `show_graphics` (~237–245) | char + fixed `0x07` | char `GLYPH[p]` + `ATTR[p]` |
| `demo/calib.c` | `blit` | char + `0x07` | only if calib adopts the scheme |

The `'S'` shaded write path (`show_full` / boxview shaded) is the **exception** — keep as-is.

### (3) Host encoders / format  *(NO change — by design)*
`boxlib.pack`, `demo/convert/pack.py`, `encode_movie.py`, `encode_stable.py`, `encode_roto.py`,
`encode.py`, and `encode_shaded.py` all stay **pattern-native** (raw 0..255). The Explore's
"encoders emit 0..127, will break" concern is dissolved by mapping in the player: the player no
longer treats a pattern byte as a char code, so emitting `0..127` is fine.

### (4) Graphics-mode players  *(UNAFFECTED — note why)*
`demo/player.c` (mode 12h), `demo/player40.c` (mode 40h, the on-card graphics path),
`demo/render.c` use a **pixel LUT** indexed by pattern → raw pixels; no font, no attribute byte.
Inversion is a text-mode-attribute trick → these need **no change**.

### (5) Host renderers / Mac side  *(UNAFFECTED)*
`boxlib.render_fb_1bpp`, `convert.preview_gray`, `virtvga/boxclient` (`_common.render_rgb` via
`demo/render.py`) expand patterns straight to pixels — independent of how the DOS side stores
glyphs. Showcase GIF etc. keep working unchanged.

## Open questions / verification TODO (mark ✅ only after these)
- **On-plasma inverse-video check:** confirm `A_INVERSE = 0x70` (black-on-amber) lights the
  **background** correctly in the Compaq's normal (non-half-intensity) text mode. Per project
  norm this can only be proven on hardware (via the `bridge/` loop + a `calib`-style probe).
- **Measure the real mono fps** with 4000-byte writes vs today's 2000 (emulated + on-hardware).
- **Decide the canonical bit convention** once (`128 + min(N, 255-N)`) and put `GLYPH[]`/`ATTR[]`
  in a single shared header so every player agrees (single source of truth, like `box_proto.h`).
- **Mixed text+graphics demo:** smallest proof = box image with a live ROM-font status line.

## Implemented — the captioned `.CAP` path (2026-06-07)

Shipped as the first concrete use of the scheme: **real ROM-font captions over the box
image** (the Matrix Construct scene). Files:

- `demo/caption/halffont.py` — the `pattern↔(char,attr)` mapping, the single source of
  truth the encoder, the preview, and the C font layout all agree on
  (`char = 128 + min(p,255-p)`, `attr = 0x07` normal / `0x70` inverse).
- `demo/caption/track.py` — parse a `start end text[@row]` caption file; bake centered
  ASCII on a cleared black strip so amber letters stay legible over the bright image.
- `demo/encode_captioned.py` — source frames → `.CAP` (PXM1, `frame_bytes=4000`); picture
  via the `encode_stable` global-tone / `stable_video` path, captions composited per frame.
- `demo/caption/preview.py` — Mac-side faithful render (box cells exact; letters from a
  monospace approximation of the ROM font) → mp4/png.
- `demo/textplayer.c` — the unified menu player now does **mono / shaded / `.CAP`**. For
  `.CAP` it loads the half-font (box→128–255, ROM kept in 0–127 via `load_hfont` on DOSBox
  / `compose_hfont`+23C6h on hardware) and writes char+attr in **normal** text mode.

**Verified in DOSBox** (`build/cap_dos_textcap.png`, `cap_dos_menu2.png`,
`caption/preview.py` frames). `playcpq.c` left as the minimal mono fast-path (not
duplicated — `textplayer.c -dCPQ` is the unified real-hardware player).

### The 3-colour clarification (important)
The plasma's verified palette is **off / `0x07` dim / `0x0F` bright over BLACK** — but that
is the **half-intensity (shaded) mode** (`23C6h` bits 5-7 = 4), which suppresses the
background. `.CAP` deliberately runs in **NORMAL** text mode (`23C6h` = 0), where the
attribute is plain CGA and a **background colour is available** — `attr 0x70` = black-on-
amber = inverse video, the same mechanism DOS uses for highlighted menu bars. That lit
background is what draws the "mostly-lit" cells (bright scene areas) with only 128 glyphs.

### The one open hardware question + the probe
Nobody has drawn a background-colour cell on *this* panel yet. It works in DOSBox (CGA
backgrounds supported). `demo/invtest.c` → `INVTEST.EXE` is the on-plasma probe: in normal
text mode it shows a dark box glyph (`0x80`) under `attr 0x07` (should be BLACK) next to the
same glyph under `attr 0x70` (should be a SOLID AMBER cell). If it lights amber, `.CAP` is
hardware-valid. **Fallback if it doesn't:** `23C6h` alt-font mode (=3) — box glyphs in font
block 0, ROM letters in block 1, selected by the intensity bit (`0x07` vs `0x0F`), using
only the confirmed colours and no lit background (needs a 2nd glyph block on the panel).
Note alt-font still gives a **1-bit** box image (bit 3 is the block selector, so there's no
dim/full level in that mode).

## Shaded + captions — the mode conflict, and the box-pixel route (2026-06-07)

Crisp ROM text + amber **shading** cannot coexist on this panel. The `23C6h` register gives
attribute bit 3 ONE global meaning at a time: half-intensity (=4, bit 3 = dim/full) **or**
alt-font (=3, bit 3 = font-block) **or** reverse, etc. — never two at once. So:
- shading ⇒ half-intensity mode ⇒ single 256-box-glyph font, bg suppressed ⇒ no room for text.
- text ⇒ inversion (normal-mode bg) or alt-font ⇒ no dim/full level ⇒ 1-bit box.

There is no mode with both amber levels and a second font block / lit background. The
achievable "shaded + captions" therefore keeps **pure half-intensity shaded mode** and bakes
the caption into the picture as **FULL-level box-pixels** (`demo/caption/boxtext.py`,
`demo/encode_shaded_captioned.py`): bright amber subtitles over the multi-level shaded image,
at the movie's 160×100 box resolution. It's a plain `.SHD` (plays in `M_SHADED`, no C change)
and needs **no** unverified hardware. Tradeoff vs `.CAP`: the text is chunky (box-res), not
crisp ROM glyphs. So the two captioned products are:
- `.CAP` — crisp ROM text + **1-bit** box (normal mode + inversion; gated on `INVTEST`).
- `.SHD` (captioned) — **amber shading** + chunky box-pixel text (confirmed hardware now).
