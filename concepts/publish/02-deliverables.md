# What this project actually delivers

This repo looks like "one bootable disk image for one old laptop," but it's really
**five reusable things**. Publishing it well means making each one discoverable on
its own. Below: plain-English description, who'd care, and where it lives today.

---

## 1. A generic 1-bit screen downsampler (CGA / plasma / any mono display)

**What it is:** a modular pipeline that turns any modern image or video frame into a
clean 1-bit (black/white) picture tuned for low-res monochrome displays — CGA, the
Compaq plasma, e-paper, OLED tickers, anything 1-bit.

**What's in it:** luma mapping, tone ops (gamma/contrast/CLAHE/unsharp), resampling
(box/lanczos/area...), gamma-correct linear working space, **14 dithering algorithms**
(threshold, Bayer, blue-noise + temporal blue-noise, Floyd–Steinberg, Atkinson,
Jarvis, Stucki, Burkes, Sierra, DBS), switchable via profile dicts, with A/B contact
sheets to compare them.

**The non-obvious wins it encodes:** dither in *linear* light (#1 quality win);
for *video*, ordered/blue-noise beats error-diffusion because it's temporally stable
(error-diffusion "boils" in motion); Atkinson for legibility; DBS for hero stills.

**Who cares:** anyone targeting a 1-bit or low-color display; demoscene; e-paper devs.
**Today:** `demo/convert/` + `demo/run_convert_test.py` + `demo/boxlib.py`.

---

## 2. A PicoMEM setup that enables *agentic* remote control of real DOS hardware

**What it is:** the plumbing to drive a real DOS machine from a Mac (or an AI agent)
over Wi-Fi only, when there's no serial port and no usable SMB — send a command,
get its output, move files, in a loop.

**What's in it:** the **FTP-mailbox control loop** (a DOS batch agent polls a shared
folder for `CMD.GO`, runs it, uploads `OUT.TXT`; the Mac driver writes commands and
reads replies — strict request/response, atomic writes), plus the design for a
Stage-2 interactive shell (mTCP remote shell + B800 screen capture). It also documents
the *real-world networking* that makes this possible at all (phone-hotspot-forced-to-
2.4GHz, shared `172.20.10.x` subnet, the macOS-26 dead ends).

**Who cares:** retro hobbyists wanting to automate a vintage box; anyone building an
agent that operates real hardware over a constrained link.
**Today:** `bridge/` (+ the "Remote control loop" and "Getting online" sections of the
root README and `ftp_server.py`).

---

## 3. A reproducible recipe to revive a Compaq Portable III via PicoMEM

**What it is:** the end-to-end, gotcha-annotated procedure to boot a floppy-less
Compaq Portable III (286) from an SD-card disk image served by a PicoMEM ISA card —
build the image, lay out the card, configure the PicoMEM and Compaq SETUP, get
networking up.

**What's in it:** the FAT16/MBR image-build pipeline (mtools + dosbox-x with
`cputype=auto`), the SD-card layout, the PicoMEM/Compaq configuration steps, and a
dense set of **hard-won gotchas** (partition type 0x06 not 0x0E; PicoMEM/real-drive
coexistence; the CD-driver-hangs-the-286 trap; the Mac card-reader `unmount` vs
`eject` gotcha; 8.3 filename limits; etc.).

**Who cares:** the (small but real) community reviving Portable III / PicoMEM rigs.
**Today:** `picomem/` (build pipeline + SD layout) + the bulk of the root README's
"Hard-won gotchas," "Deploy & boot," and "Updating the image" sections.

---

## 4. YouTube → 1-bit video subsampling support

**What it is:** the workflow to pull a section of a YouTube video and turn it into a
box-pixel movie the vintage machine can play — without downloading hours of footage.

**What's in it:** sectioned `yt-dlp` extraction (`--download-sections` +
`--force-keyframes-at-cuts`), feeding frames through the downsampler (#1) into the
`MOVIE.BIN` format (`PXM1` header + 2000-byte frames), with MP4 previews so the Mac
preview matches what the Compaq renders.

**Who cares:** anyone wanting "real video" on a 1-bit/retro display from online sources.
**Today:** `demo/encode_movie.py`, `demo/run_movie.py`, `demo/doom/` workflow + the
README's "Tooling gotchas" note on sectioned downloads.

---

## 5. A DOOM-driven "virtual graphics card" — Mac sender + DOS client

**What it is:** a streaming display pipeline where a host (Mac) acts as a virtual
graphics card: it captures a real graphics-mode program (DOOM), downsamples each
frame to the 160×100 box format, and streams 2000-byte pages over the network to a
thin DOS client that just blits them. The "GPU" lives on the Mac; the vintage box is
a dumb framebuffer. **All developed and tested on the Mac, targeting the Compaq.**

**What's in it:** the **sender** — a patched dosbox-staging with an internal
"boxstream" card that taps `RENDER_EndUpdate`, dithers, packs, and streams over TCP
(byte-identical to the Python `boxlib`; live-tested with shareware DOOM at ~64 fps);
a terminal Braille viewer; a parity/perf/latency test suite; and the **DOS receiver
client** design (NE2000/mTCP second DOSBox) for the Compaq direction. Plus the two
on-target players: `player40.c` (mode-40h graphics) and `textplayer.c` (the
reprogrammed-font fast path, ~164 fps).

**Who cares:** anyone interested in remote-framebuffer / thin-client rendering for
constrained machines; the "offload the GPU to a modern host" pattern.
**Today:** `virtvga/` (`boxstream/`, `integration.patch`, `build.sh`, tests, demo) +
`demo/player40.c`, `demo/textplayer.c`, and the `CONCEPT.md` / `VIDEO.md` / `LIMITS.md`
design trilogy.

---

## How the five fit together

```
  YouTube / any video ──▶ (1) downsampler ──▶ MOVIE.BIN ──┐
                                                          ├─▶ (5) player on Compaq
  DOOM on Mac ─▶ (5) boxstream sender ─▶ TCP/NE2000 ──────┘   (mode-40h / font path)
                                                                     ▲
  (3) Compaq+PicoMEM revival = the machine this all runs on ────────┘
  (2) agentic control loop = how the Mac drives/automates that machine
```

The shared currency is the **2000-byte box page** (160×100 mono, `bit = row*2+col`),
defined once in `boxlib.py` and matched byte-for-byte by every C player and the
DOSBox sender. That single format is what lets these five pieces interoperate.
