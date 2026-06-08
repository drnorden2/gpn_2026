# showcase — composite GIFs

Renders the project's signature images: our box-pixel pipeline output composited
into the screen of a **real Compaq Portable III photo** (your own hardware photo,
placed at `showcase/build/compaq_photo.jpg`).

Three showcase pieces, all generated from pre-encoded `.CAP` movies or source frames:

| Command | Content |
|---|---|
| `capture_stream.py && render_composite.py --shadecap build/doom_live.cap` | DOOM — live-captured frames direct from the C++ encoder (exact Compaq output) |
| `render_composite.py --cap demo/dosroot/MATRIX_HS.CAP` | Matrix scene with 128-glyph half-font + captions |
| `render_composite.py` | Matrix clip through the 1-bit convert pipeline |

## Quick start

```sh
# 1. place your own hardware photo (portrait, screen visible):
cp /path/to/your/compaq_photo.jpg showcase/build/compaq_photo.jpg

# 2. detect the screen quad and update DEFAULT_QUAD in render_composite.py
/usr/bin/python3 showcase/detect_quad.py showcase/build/compaq_photo.jpg

# 3a. DOOM title screen (halfcell, gamma-corrected live-stream path)
#     glob selects frames 1-19 (title logo) only — f00[01][0-9].png
/usr/bin/python3 showcase/render_composite.py \
  --src 'demo/doom/play/f00[01][0-9].png' --shade \
  --out showcase/build/compaq_doom.gif

# 3b. Matrix half-glyph + captions
/usr/bin/python3 showcase/render_composite.py \
  --cap demo/dosroot/MATRIX_HS.CAP --out showcase/build/compaq_mxhs.gif

# 3c. Matrix 1-bit (original pipeline)
/usr/bin/python3 showcase/render_composite.py
# -> showcase/build/compaq_matrix_photo.gif
```

## What makes it honest

Every on-screen pixel goes through the **actual project pipeline** — the same
`TEXTPLAY.EXE` / `BOXALL.EXE` code that runs on the real hardware.

For `.CAP` sources (`--cap`): `caption/preview.py` expands half-glyph char+attr pages
using all six attr variants (0x07 full, 0x08/0x0F dim, 0x70 inverse-full, 0x80
inverse-dim, 0x00 off) with the amber plasma palette.

For `--shade` PNG sources: `shade.encode_frame()` does block-truncation coding in
linear light, with CLAHE + `luma ** 0.42` pre-applied to match `doom-shaded.conf`'s
`boxstream_clahe=true` + `boxstream_shade_gamma=42` — identical brightness to the
real live stream.

## Files

```
render_composite.py   primary: --cap or --src PNG glob -> composite GIF
detect_quad.py        helper: auto-detect screen corners in a hardware photo
matrixgif/
  plasma.py           1-bit intensity -> amber recolor
  gifwriter.py        frames -> shared-palette looping GIF (Pillow)
build/                output + hardware photo (git-ignored)
```
