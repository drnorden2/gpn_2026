# Engineering learnings worth foregrounding

These are the non-obvious findings that make the project interesting to readers —
the "why this was actually hard" highlights. The exhaustive gotcha list stays in
`docs/gotchas.md` (from the root README); this is the curated reel for the front
door / a write-up.

---

## Display & rendering

- **The original demo targeted the wrong hardware.** `player.c` was written for VGA
  (mode 12h, A000 framebuffer, Sequencer registers) — but the Portable III is a
  *CGA superset* with a proprietary 640×400 plasma, no VGA. DOSBox hid this by being
  a VGA emulator; the demo proved the *algorithm* but never the *hardware target*.
  Lesson: emulator-green ≠ hardware-correct when the emulator is more capable than
  the target.

- **The plasma's framebuffer is 4-way interleaved at B800**, AT&T 6300 / Olivetti
  M24 style: `scanline N → B800:(N&3)*0x2000 + (N>>2)*80`. Just like CGA's even/odd
  interleave, extended from 2 banks to 4.

- **The font is RAM, not ROM** (port 23C6h bit 3 maps the character generator) — this
  *reversed* an earlier design pivot. It means the "elegant" approach is viable:
  reprogram the 256 glyphs to box patterns and **a frame is just writing 2000
  character bytes** — the hardware expands byte→pixels for free. ~164 fps vs ~6 fps
  for software expansion (~27×). The single biggest performance lever, recovered by
  one researched hardware fact.

- **Counter-intuitive irony:** full 640×400 1bpp render (`rep movsw`) is *cheaper*
  than box expansion (per-pixel gather). The box format trades transport bandwidth
  for CPU expansion cost — the whole design tension in one line.

## Image quality (the downsampler)

- **Dither in linear light — the #1 quality win, nearly free.** The same
  Floyd–Steinberg looks washed-out in perceptual space and correct in linear space
  (value 128 ≈ 22% brightness on a 2.2-gamma panel).

- **For video, the dither *family* matters more than the algorithm — and the
  intuition is backwards.** Error diffusion (FS/Jarvis/Stucki) "boils": its noise
  crawls frame-to-frame in motion, and **delta encoding becomes worthless** (FS
  churns ~65% of cells/frame). Ordered **blue-noise** uses a fixed mask → temporally
  stable → calmer video *and* ~7× better delta, even if a single still looks slightly
  worse. The codec's **temporal stability, not per-frame quality, governs frame
  rate** on a constrained machine.

## The hard limits (and why they're hard)

- **160×100 is an intrinsic wall** for any one-byte-per-cell scheme: 256 patterns =
  8 boxes = 2×4 sub-pixels × 80×25 cells. No engineering past it without abandoning
  the byte-per-cell format (→ 16× more data).
- **Transport, not CPU, caps full-resolution:** ~15 fps transport-bound over the
  PicoMEM NE2000 for full 640×400, before CPU/plasma costs.

## Networking reality on modern macOS (the time-sinks)

- **Phone hotspot must be forced to 2.4 GHz** (iPhone "Maximize Compatibility")
  because the Pico W is 2.4-only and client-only. Joining the Mac to the same hotspot
  puts both on `172.20.10.x` → direct reachability → the whole control loop works.
- **Verified dead ends on macOS 26** (don't re-try): no Bluetooth PAN since Monterey;
  Android RNDIS USB tethering has no macOS driver (link-local only); iPhone USB
  tethering won't coexist with being on that iPhone's Wi-Fi; SSID/password are hidden
  from the terminal since Sequoia. SMB1 server for a DOS client is unusable → FTP is
  the realistic Mac↔DOS transport.

## Toolchain / process traps

- **DOS 8.3 caps program base names at 8 chars** — a 9-char `.EXE` silently runs a
  *different* file or "Bad command or file name." Cost real debugging time.
- **Open Watcom `-ox` elides side-effect-free spin loops** — an empty `for(;;);`
  "hold" was optimized away; need a `volatile` read or a real port I/O.
- **DOSBox `cycles=max` runs faster than wall-clock**, so BIOS-tick delays elapse too
  early; use fixed `cycles` for real-time pacing.
- **Mac card reader: `diskutil unmount`, never `eject`** — eject powers the reader
  down and it won't re-detect on soft reinsert, making writes silently hit a stale
  card. **Always read-back-verify** card writes.
- **dosbox-x needs `cputype=auto`** to boot MS-DOS — strict `286` floods invalid-opcode
  faults (real Compaq hardware boots the same disk fine).

## The architectural through-line

A single **2000-byte box page** format (160×100 mono, `bit = row*2+col`), defined
once in `boxlib.py`, is matched byte-for-byte by the Python encoder, both C players,
and the patched-DOSBox sender. That one invariant is what lets a Mac "virtual
graphics card," a YouTube clip, and a 286 plasma all speak the same language — and
it's enforced by **fail-hard byte-exact tests**, not eyeballing.
