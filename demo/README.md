# Box-pixel video demo

Proves the CONCEPT.md rendering pipeline end-to-end in DOSBox: a 160×100
monochrome image → 2000-byte frame → byte-for-byte-correct framebuffer on
(emulated) DOS hardware.

## Two demos

| Harness | Renderer | Target | Output |
|---|---|---|---|
| `run_demo.py` | `render.asm` (NASM `.COM`) | VGA mode 13h, box=2 → **320×200** | `build/demo_out.png` |
| `run_c.py` | `render.c` (Open Watcom 16-bit / 286) | **640×400 1bpp** = real Portable III VRAM, box=4 | `build/demo_c.png` |

`run_c.py` is the real target architecture: builds the 256-entry LUT (byte →
8×16 1bpp cell block) and expands the frame into a 32000-byte 1bpp 640×400
framebuffer — each cell is exactly one byte (8px) wide, so byte column == cell
column. Displayed live via VGA mode 12h (all planes → white).

## Text-mode font player (the fast path — chosen architecture)

`textplayer.c` is the **reprogrammed-font** player: it reloads the 256-glyph
8x16 font so glyph N == box pattern N, then a frame is just **2000 character-byte
writes** to a text page — the hardware expands byte→pixels for free (no per-frame
pixel loop). Double-buffered via BIOS page-flip; 8-dot cells (gap-free, matches
the Portable III). Measured **~164 fps** render on an emulated 286 vs ~6 fps for
graphics-mode software expand (`bench_text.py`).

```bash
python3.13 run_text.py --view     # play looping in DOSBox via the font path
python3.13 bench_text.py          # 286 render benchmark (text vs graphics)
```

On the real Portable III: swap the font upload (`INT 10h AX=1110h` → char-gen RAM
at port 23C6h) and use its native 80x25/8x16 text mode; the per-frame loop is
identical. Verify on 86Box (Compaq Portable III). See `../VIDEO.md`, `../LIMITS.md`.

## Movie player (graphics-mode, superseded)

`run_movie.py` encodes a 640×400 frame sequence into a streamable **box-pixel
movie** and plays it with a DOS player:

- `encode_movie.py` → `dosroot/MOVIE.BIN` (`'PXM1'` | u16 count | u16 frame_bytes
  | count×2000 frames) + `build/matrix_movie.mp4` preview.
- `player.c` → DOS player: streams `MOVIE.BIN`, LUT-expands each frame to the
  640×400 1bpp framebuffer, vsync-blits in VGA mode 12h at ~15 fps. Default
  plays one pass; `-dVIEW` loops until a key. Dumps frame 0 for byte-exact verify.

Proven on the full 360-frame Matrix clip (vendored in `demo/source_frames/`), 703 KB movie.

```bash
python3.13 run_movie.py            # encode full clip, build player, verify
python3.13 run_movie.py --view     # ...and loop it on screen until a key
```

## Run

```bash
cd demo
python3.13 run_demo.py   # NASM / mode 13h
python3.13 run_c.py      # Open Watcom C / 640×400 1bpp (needs Docker + the OW image)
```

Both **fail hard** unless the DOS program's framebuffer dump (`DUMP.BIN`) matches
`boxlib`'s independently-computed reference exactly — no soft pass.

## Files

- `boxlib.py` — single source of truth: bit order (`bit = row*2 + col`),
  geometry, `pack()`, `render_fb()` (box=2), `render_fb_1bpp()` (640×400),
  `unpack_1bpp_to_gray()`.
- `encode.py` — image → `FRAME.BIN` (2000 bytes) + `build/source.png`.
- `render.asm` / `render.c` — the two DOS renderers.
- `dosroot/` — mounted as `C:` in DOSBox (`FRAME.BIN`, the built program, `DUMP.BIN`).
- `build/` — configs, logs, PNGs, intermediate objects.

## Toolchain

NASM 3.01 · Open Watcom 2.0 (`mmastrac/openwatcom:2021-06-01`, 16-bit `wcc -2`)
· DOSBox Staging 0.82.2 · ImageMagick.

## Not yet (see CONCEPT.md)

- Double buffering (gated on Portable III VRAM size).
- NE2000 transport (Pico W → emulated NIC → DOS) instead of a mounted `FRAME.BIN`.
- Dithered real-image / video input in `encode.py` (currently a synthetic pattern).
