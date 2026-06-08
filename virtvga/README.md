# virtvga — virtual box-pixel streaming graphics card for DOSBox

Self-contained bundle of the DOSBox-internal "boxstream" graphics card: when the
emulated machine enters a **graphics mode**, it downsamples each frame to
**160×100 monochrome**, Floyd–Steinberg dithers, packs it into a **2000-byte box
page** (80×25 cells, one byte per 2×4 box, `bit = row*2 + col`), and streams it
over TCP to any client. This is the **sender** half of the Compaq Portable III
display pipeline; the page format is identical to `../demo/boxlib.py`.

The same patched DOSBox also carries **audio**: the `boxaudio` virtual sound card
taps the fully-mixed master output and streams configurable PCM over TCP (see
*Audio streaming* below). One binary, two streams — video on 6400, audio on 6401.

## Contents

```
build.sh             Clone dosbox-staging @ pinned commit, patch, build (Ninja+vcpkg)
run-demo.sh          Launch DOOM (mode 13h, wireframe-capable build) → TCP 6400 (SENDER)
run-demo-std.sh      Launch STOCK FastDoom (Mode-Y via DOS/32A) → TCP 6400      (SENDER)
run-recv.sh          Launch the second DOSBox that renders the stream      (RECEIVER)
integration.patch    Our 6-file diff to dosbox-staging (render + mixer hooks, config, build)
boxstream/           The video sender module (copied into dosbox src/hardware/boxstream)
  box_encode.{h,cpp}   Pure encoder: FS dither + box pack (byte-identical to boxlib)
  box_stream.{h,cpp}   TCP server + decoupled native worker + per-format downsample
  viewer.py            Zero-dep terminal Braille viewer
  verify_encode.py     Parity check vs boxlib
  README.md            Module-level design notes + v2 roadmap
  tests/               Test + performance suite
boxaudio/            The AUDIO sender module (copied into dosbox src/hardware/boxaudio)
  box_audio.{h,cpp}    Master-mix tap + resample/requantise + paced-FIFO TCP server
  player.py            Zero-dep reference client: header parse + WAV record + VU meter
  tests/               Tone-capture test suite (TONE.COM via PC speaker)
dos/                 The RECEIVERS: BOXVIEW.EXE (video) + SBPLAY.EXE (audio) + builds
demo/                Self-contained DOOM demo (FDOOM13H.EXE, doom1.wad, conf)
```

## The receiver (second DOSBox) — the loop is now closed

`run-demo.sh` is the **sender**; `dos/` is the **receiver**. A second DOSBox runs
`BOXVIEW.EXE`, which connects over the emulated **NE2000 + mTCP** (slirp backend)
to this server on the host and renders the live box pages in **VGA mode 13h**
(each box → a 2×2 pixel block, 320×200). Verified live with DOOM. This is the
v2 "NE2000/mTCP DOS receiver" — see `dos/README.md` for the build, the wiring,
and the gotchas (generic NE2000 packet driver, `libslirp.dylib`, slirp NAT,
large-model render). Run it:

```bash
./run-demo.sh &     # sender: DOOM on :6400
./run-recv.sh       # receiver: renders the stream in a second DOSBox
```

## Quick start

```bash
./build.sh                                   # first build: ~clone + deps + compile
./run-demo.sh                                # DOOM streams on TCP 6400
python3 boxstream/viewer.py                  # (another terminal) watch it live
python3 boxstream/tests/run_tests.py         # full test + performance suite
```

`build.sh` needs internet on first run (clones dosbox-staging and builds vcpkg
deps). The binary lands at `build/dosbox-staging/build/ninja-release/dosbox`.

## What's verified (test suite scorecard)

| Check | Result |
|---|---|
| encoder parity | byte-for-byte identical to `boxlib` (2000/2000) |
| encoder benchmark | ~139 µs/frame, ~7,000 fps native capacity |
| graphics stream | live DOOM ~64 fps, ~14 ms median latency, ~100% live |
| text-mode gating | card sends nothing at the DOS prompt |

## How it works (low-latency, decoupled)

- Tap in `RENDER_EndUpdate`, gated on `video_mode.is_graphics_mode` +
  `updating_frame` — fires on the presented page (incl. double-buffer flips),
  not a host timer.
- Render thread only copies the source frame into a latest-wins slot and signals
  a condition variable; a **native worker thread** does all encode + network
  work. Independent of `cycles=` throttle. `TCP_NODELAY` on.

## Config (in the DOSBox `.conf`)

```ini
[boxstream]
boxstream_enabled = true       # default false
boxstream_port    = 6400
boxstream_dither  = bluenoise  # bluenoise (default) | bayer | floyd
boxstream_linear  = true       # linear-light encode (default true)
```

The 1-bit encode defaults to the `stable_video` profile from the convert/
findings — **linear light + temporally-stable blue-noise** — which gives correct
blacks and no motion "boiling". See `boxstream/README.md` → *Encode quality*.

## Wire protocol (v1)

Raw 2000-byte pages, back to back. One `recv` of 2000 bytes = one frame. A client
that connects before graphics mode blocks until the first frame (correct — text
mode streams nothing).

## Audio streaming (`boxaudio`)

The companion sound card. It taps `mix_samples()` in `src/audio/mixer.cpp` — the
**fully-mixed master output** (SB, OPL/AdLib, PC speaker, GUS, CD, Covox already
mixed and resampled) — so it is **source-agnostic**, not Sound Blaster-specific.
On the mixer thread it downmixes → one-pole anti-alias → linear-resamples →
requantises to a compact wire format and pushes bytes into a **paced FIFO**; a
worker thread serves them over TCP. Audio can't drop samples like video drops
frames, so this is a real FIFO (bounded to ~1 s; overflow drops the *oldest* bytes
and logs it), not the video card's latest-wins slot.

Config (in the DOSBox `.conf`):

```ini
[boxaudio]
boxaudio_enabled = true      # default false
boxaudio_port    = 6401
boxaudio_rate_hz = 11025     # resampled to this; 4000–48000
boxaudio_bits    = 8         # 8 (unsigned, SB-style) or 16 (signed LE)
boxaudio_stereo  = false     # mono default (single-speaker target)
```

Wire protocol: on connect the server sends a **12-byte header** — magic `BXA1`,
`u32` sample rate (LE), `u8` bits, `u8` channels, 2 reserved — then a continuous
raw PCM byte stream in that format (8-bit **unsigned**, 16-bit **signed LE**, stereo
interleaved L,R). The format matches Sound Blaster DMA conventions so the receiver
feeds bytes straight to the card.

Watch/record it on the Mac:

```bash
python3 boxaudio/player.py 127.0.0.1 --seconds 8 --out cap.wav --play
python3 boxaudio/tests/run_tests.py          # header/format + 440 Hz tone capture
```

The receiver (`dos/SBPLAY.EXE`) and the all-on-Mac audio round-trip test are in
`dos/README.md`.

## Run against an existing build

The test suite and demo use `build/dosbox-staging/...` by default; override with
`BOXSTREAM_DOSBOX=/path/to/dosbox` (video) or `BOXAUDIO_DOSBOX=...` (audio).

## Roadmap (v2)

- ✅ **NE2000/mTCP second-DOSBox DOS receiver client** — built (`dos/`, `run-recv.sh`).
- ⏳ shadow-VRAM page dedupe; delta / dirty-cell RLE (informed by
  `../../projects/private/p70/virtVGA`); ordered dither option. See `boxstream/README.md`.
