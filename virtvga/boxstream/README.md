# boxstream — a virtual box-pixel streaming graphics card for DOSBox

This device is **mode-aware** (the BXV2 protocol). It taps every presented frame
and streams it over TCP to any connected client, tagged by mode:

- In a **graphics mode** it downsamples the frame to **160×100 monochrome**,
  dithers it, packs it into a **2000-byte "box page"**, and sends it as a
  `'G'` frame.
- In a **text mode** it reads the guest's **real 80×25 char+attr screen**
  (4000 bytes) straight from emulated B800 and sends it verbatim as a `'T'`
  frame — colours and box-drawing characters preserved, NOT downsampled. This
  is the "when in text mode we transfer the normal text" path.

The receiver keys off the frame *kind* changing to swap its font table
(box-glyphs on graphics, ROM font restored on graphics→text). It is fully
internal to the emulator and auto-arms — nothing is loaded inside DOS.

The 2000-byte box page is the exact wire format of the `compaq-portable` project:
80×25 cells, one byte per cell, each byte a 2×4 grid of on/off "boxes" with
`bit = row*2 + col`. Frames are interchangeable with that pipeline and the
DOS-side renderer.

## Why it's low-latency and decoupled

- **Trigger:** the tap is in `RENDER_EndUpdate`, gated on `render.updating_frame`.
  It fires on each presented frame — including a double-buffer/page-flip — not on
  a host timer or vsync. If `render.src.video_mode.is_graphics_mode` it submits the
  rasterised page (`BOXSTREAM_SubmitFrame`); otherwise it reads the guest's real
  char+attr text page from emulated memory (`MEM_BlockRead` at `0xB8000` + the BDA
  `CURRENT_START` offset `0040:004E`) and submits it as text (`BOXSTREAM_SubmitText`)
  — the real characters, not the rasterised pixels.
- **Decoupled:** the render thread only does a cheap copy of the source frame
  into a single latest-wins slot and signals a condition variable. A native
  worker thread wakes immediately, does all the downsample/dither/pack/network
  work, and broadcasts. The emulator never waits on encoding or the network, so
  throttling the DOS machine (`cycles=`) does not throttle the stream.
- **No Nagle:** the reused asio socket wrapper sets `TCP_NODELAY`.

## Files

| File | Role |
|---|---|
| `box_encode.{h,cpp}` | Pure encoder: FS dither + box pack. Byte-identical to `boxlib`. No DOSBox deps. |
| `box_stream.{h,cpp}` | TCP server, worker thread, per-pixel-format downsample, frame submit. |
| `tests/` | Test + performance suite (see below). |

Integration points: `src/gui/render/render.cpp` (the tap),
`src/dosbox.cpp` (config + init/destroy), `src/hardware/CMakeLists.txt`.

## Configuration

```ini
[boxstream]
boxstream_enabled = true       # default false
boxstream_port    = 6400       # listens on all interfaces ("any client")
boxstream_dither       = bluenoise  # bluenoise (default) | bayer | atkinson | floyd
boxstream_linear       = true       # process in linear light (default true)
boxstream_autocontrast = true       # per-frame tone stretch (default true)
```

## Encode quality (the full pipeline)

The 1-bit reduction is where image quality is won or lost. The stream encoder
mirrors the stages of the `../../demo/convert/` pipeline (the host-side renderer
that `../../showcase` and `../../demo/bench` use), so the live stream matches that
quality: **linear light → autocontrast tone → ordered/diffusion dither**. Defaults
follow the convert `stable_video`/`atkinson` profiles:

- **`boxstream_linear = true`** — downsample + dither in **linear light**. The #1
  win, nearly free: midtones land at the correct brightness instead of a
  washed-out, too-bright image (128 ≈ 22 % light on a 2.2-gamma panel). Turn off
  only to reproduce the old perceptual-space output.
- **`boxstream_dither`:**
  - **`bluenoise`** (default) — void-and-cluster ordered mask (embedded
    `blue_noise.h`). **Temporally stable**: a static region encodes to the same
    bits every frame, so it doesn't shimmer — the right choice for live video,
    and it makes the v2 page-dedupe possible.
  - **`bayer`** — 8×8 ordered matrix; also stable, but visibly structured.
  - **`atkinson`** — error diffusion that keeps only 6/8 of the error: crisp,
    high-contrast, clean midtones — best for **title/HUD legibility** (the convert
    `atkinson`/`legible` profiles). Like FS it boils on motion.
  - **`floyd`** — Floyd–Steinberg error diffusion. Sharpest on a *still*, but it
    "boils" frame-to-frame on motion. This is the original behaviour and stays
    **byte-identical to `boxlib`** (the parity test exercises it).
- **`boxstream_autocontrast = true`** — the convert **tone stage**: stretch each
  frame's 1st..99th percentile to the full range before dithering. This is what
  rescues dark content (dim game scenes/menus) that linear light alone would crush
  below the 1-bit threshold — without washing out bright frames. It fixed stock
  DOOM's dark attract screens (previously worked around with perceptual space).

Error-diffusion families (FS/Atkinson/Stucki) are great for stills but boil on
video; ordered masks trade a touch of still-sharpness for motion stability.
For motion use `bluenoise`; for a static title/HUD use `atkinson`.

Still missing vs. convert (future work): lanczos resample (we box-average) and
CLAHE local contrast (we do global autocontrast); both are secondary wins.

## Wire protocol (BXV2 — typed, mode-aware)

**Single source of truth: `box_proto.h` (C++) / `box_proto.py` (Python).** BXV2
is a **breaking** bump from the old headerless raw-2000 format (BXV1).

On connect the server sends a 4-byte greeting **`BXV2`**, then a stream of typed
frames. Each frame is a **4-byte header** followed by its payload:

```
[uint8 type][uint8 kind ('G'|'T')][uint16 length, little-endian][ length bytes ]
```

- **`'G'` graphics:** `length == 2000`, the box page (unchanged encoding).
- **`'T'` text:** `length == 4000`, the guest's 80×25 char+attr cells
  (`char,attr,char,attr,…` exactly as in B800).

Both kinds are **latest-wins** (stale frames dropped — the single submit slot is
tagged with the kind). The receiver infers a graphics↔text **transition** purely
from `kind` changing, and (re)loads its font table on that transition only (no
per-frame thrash). Every `:6400` consumer parses the greeting + typed headers —
`viewer.py`, `boxclient/*`, `boxview.c`, and the test suites.

## Running the DOOM demo

```bash
# paths are relative to virtvga/ (the bundle root); doom-wireframe is vendored here.
cd doom-wireframe/dos
SDL_AUDIODRIVER=dummy \
  ../../build/dosbox-staging/build/ninja-release/dosbox \
  --noprimaryconf --nolocalconf --conf boxstream-doom.conf
# then, in another shell — live terminal view:
python3 ../../boxstream/viewer.py
```

FastDoom enters VGA mode 13h and runs its attract demo automatically; the card
arms and streams.

## Tests + performance

```bash
cd src/hardware/boxstream/tests
python3 run_tests.py            # full suite, prints a scorecard
```

| Check | What it proves |
|---|---|
| encoder parity | C++ encoder byte-identical to `boxlib` (2000/2000) |
| encoder benchmark | native FS+pack ≈ 290 µs/frame, ~3,400 fps capacity |
| graphics stream | live DOOM (mode 13h) → ~50 fps, ~15 ms median, ~98% live |
| text-mode capture | at the DOS prompt a **`'T'` frame carries the real marker chars** (not silence, not mush) |

Individual tools: `verify_encode.py` (parity), `bench_encode.cpp` (microbench),
`test_stream.py` (e2e capture + perf, BXV2), `viewer.py` (terminal viewer:
braille for `'G'`, real chars for `'T'`), `verify_modeaware.py` (the three
mode-aware rules end-to-end: text-as-real-text, graphics-as-box-pages,
text→graphics→text transitions, with evidence files).

All DOSBox confs run **`cputype = pentium_slow` + `cycles = fixed 60000`**
(Pentium-1 class). Fixed cycles — not `cycles=max` — is deliberate: it lets the
emulator idle between bursts so each DOSBox stays well under one host core, which
is what makes the host+receiver 2-box setup safe (stacked `cycles=max` DOSBoxes
peg a core each and can crash the host). macOS has no CPU-affinity API, so fixed
cycles is the effective 1-core limit.

## Roadmap (v2)

Informed by the `p70/virtVGA` prior art (IBM P70 streamer):

- **Shadow-VRAM page dedupe** — don't resend an unchanged packed page; send the
  last page to a newly-connected client. (Protocol-compatible.)
- **Delta / dirty-cell + RLE** encoding behind a config flag — 5–10× bandwidth
  cut; the 80×25 cells are the natural region boundary.
- **NE2000/mTCP DOS receiver** — a second DOSBox instance using its NE2000 card
  (slirp backend) + mTCP to open a TCP socket to this server and render the
  pages to a text/graphics page. Resolves the transport with no ethernet-frame
  custom protocol.
- **Ordered/Bayer dither** option for temporal stability on motion.
