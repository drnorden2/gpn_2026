# dos/ — the streaming RECEIVERS + key SENDER (second DOSBox)

The DOS halves that run in a *second* DOSBox over the emulated
**NE2000 + mTCP** (slirp) and talk to the host servers:

- **`BOXVIEW.EXE`** — video *receiver*: a **mode-aware, unified B800 + font-RAM**
  client. It stays in 80×25 **text mode** the whole time and renders everything to
  B800 — the same model the real Compaq Portable III uses (`../../demo/textplayer.c`).
  On a `'G'` (graphics) BXV2 frame it loads the **box-glyph font** and writes the
  2000 box bytes to B800; on a `'T'` (text) frame it **restores the ROM font** and
  writes the 4000 char+attr bytes verbatim. The font is swapped only on an actual
  graphics↔text **transition** (no per-frame thrash); graphics→text **restores the
  character table** so text is never box-glyph garbage.
- **`SBPLAY.EXE`** — audio *receiver*: receives the `boxaudio` PCM stream (:6401)
  and plays it through the **Sound Blaster** via 8-bit auto-init DMA double-buffering.
- **`KEYSEND.EXE`** — keyboard *sender* (the reverse direction): hooks **INT 9**,
  reads raw set-1 scancodes from port 0x60, and streams true **make/break** events
  to the host `boxkeys` server (:6402) as `BXK1` frames. This is what makes the
  receiving box a real **thin client**: receive A/V, send keyboard.

Together they close the loop the `../boxstream` / `../boxaudio` senders open and
the control direction `../boxkeys` opens — the v2 "NE2000/mTCP DOS" tree.

```
DOOM (DOSBox #1) ─ boxstream card ─ TCP :6400 ─┐  (host)
                 └ boxkeys-IN      ─ TCP :6402 ◄┐
                       ┌──────── slirp NAT 10.0.2.2 ───────┐
                       ▼                                    │
  DOSBox #2:  NE2000 ─ NE2000.COM pktdrv (int 0x60) ─ mTCP ─┤
                       ├─ BOXVIEW.EXE  ← box page → VGA mode 13h
                       └─ KEYSEND.EXE  ─ INT 9 hook → port 0x60 → BXK1 make/break ─► :6402
```

## Files

| File | Role |
|---|---|
| `boxview.c` | Video receiver: mTCP connect + BXV2 greeting/typed-frame recv + unified B800 render with box-glyph/ROM font lifecycle (`-dBVLOG` builds an instrumented variant that logs font transitions) |
| `sbplay.c` | Audio receiver: mTCP + `BXA1` header + SB 8-bit auto-init DMA double-buffer |
| `keysend.c` | Keyboard **sender**: INT 9 hook → port 0x60 set-1 scancodes → mTCP `BXK1` make/break → host :6402 |
| `keymap_sc.h` | set-1 scancode → `KBD_KEYS` wire-code tables (`kbd_main` / `kbd_ext` for E0); codes from `../boxkeys/keymap.py` |
| `boxview.cfg` | mTCP **compile-time** config (CONFIG_H: buffers, TCP-only) — shared by all three |
| `mtcp_api.{h,cpp}` | C-callable wrapper over the mTCP C++ TCP library (from the p70 prior art) |
| `mtcp/` | Vendored mTCP library source (TCPLIB/TCPINC) they link against |
| `build.sh` / `build-audio.sh` / `build-keys.sh` | Build `BOXVIEW.EXE` / `SBPLAY.EXE` / `KEYSEND.EXE` with OpenWatcom in Docker |
| `boxstream-recv.conf` | Second-DOSBox config: NE2000 on, autoexec loads pktdrv+DHCP+BOXVIEW |
| `sbaudio-recv.conf` | Audio receiver config: NE2000 + **SB16** on, autoexec runs SBPLAY (host audio on) |
| `sbaudio-loop.conf` | All-on-Mac round-trip: SBPLAY + re-stream its own SB mix on :6402 |
| `keys-send.conf` | Key-sender config: NE2000 on, autoexec loads pktdrv+DHCP+`KEYSEND 10.0.2.2 6402` |
| `keys-send-test.conf` | Same + a host-bound `[boxkeys]` (:6502) the headless test injects into to drive DOSBox#2's keyboard |
| `test_keysend.py` | Two-box end-to-end test: inject into DOSBox#2 → KEYSEND → host :6402 → DOOM video (:6400) frame-diff |
| `test_boxview.py` | Two-box end-to-end PROOF of the BOXVIEW font lifecycle: host (modecycle, TEXT→GRAPHICS→TEXT) + instrumented receiver → reads BVLOG.TXT → asserts font=BOX on `'G'`, font=ROM + real chars on `'T'`, and ROM restored on graphics→text |
| `boxtest.c` | Standalone render self-test (no network) — isolates font/VGA from TCP |
| `root/` | The DOS C: drive — `BOXVIEW.EXE`, `SBPLAY.EXE`, `KEYSEND.EXE`, `NE2000.COM`, `DHCP.EXE`, `MTCP.CFG` |

## Build & run

```bash
./build.sh                 # -> root/BOXVIEW.EXE (large model, links mTCP)
cd .. && ./run-demo.sh &   # start the sender (DOOM on :6400) first
./run-recv.sh              # start the receiver; it renders the live stream
```

`run-recv.sh` makes Homebrew's `libslirp.dylib` findable and launches the
receiver. In the guest: `NE2000 0x60 3 0x300` binds the packet driver, `DHCP`
pulls a slirp lease (10.0.2.15), then `BOXVIEW 10.0.2.2 6400` reads the 4-byte
**`BXV2` greeting** (fails hard if wrong/missing) and renders the live BXV2 stream
to B800 — box-glyphs on graphics frames, the real font + characters on text
frames. ESC quits.

All `dos/*.conf` (and `demo/*.conf`) run **`cputype = pentium_slow` +
`cycles = fixed 60000`** (Pentium-1 class). Fixed cycles — not `cycles=max` — lets
the emulator idle between bursts so each DOSBox stays under one host core, which is
what makes the host+receiver 2-box setup safe (stacked `cycles=max` peg a core each
and can crash the host). macOS has no CPU-affinity API, so fixed cycles is the
effective 1-core limit.

### Audio receiver (`SBPLAY.EXE`)

```bash
./build-audio.sh           # -> root/SBPLAY.EXE (links mTCP; same toolchain as BOXVIEW)
# sender on the host first (any audio source), e.g. the tone test:
( cd ../boxaudio/tests && SDL_AUDIODRIVER=dummy ../../build/dosbox-staging/build/ninja-release/dosbox \
    --noprimaryconf --nolocalconf --conf tone.conf ) &
# receiver in a second DOSBox (needs DYLD_LIBRARY_PATH for libslirp):
DYLD_LIBRARY_PATH=/opt/homebrew/lib \
  ../build/dosbox-staging/build/ninja-release/dosbox \
  --noprimaryconf --nolocalconf --conf sbaudio-recv.conf
```

`sbaudio-recv.conf` enables an emulated **SB16 (IRQ 5, DMA 1)** and host audio, so
you *hear* the round-tripped stream. The guest runs `SBPLAY 10.0.2.2 6401`: it
parses the `BXA1` header, pre-buffers two halves, then plays via SB auto-init DMA.
On exit it prints `blocks=… underruns=…`.

**All-on-Mac verification (no ears needed):** `sbaudio-loop.conf` makes the receiver
DOSBox *also* re-stream its own SB mix on :6402, so you can capture the full
round-trip and check the pitch survived:

```bash
DYLD_LIBRARY_PATH=/opt/homebrew/lib  ( cd root && …dosbox --conf ../sbaudio-loop.conf ) &
python3 ../boxaudio/player.py 127.0.0.1 --port 6402 --seconds 8 --out rt.wav
# verified: 440 Hz tone in -> 435 Hz out (the ~1% is the SB time-constant rate)
```

### Key sender (`KEYSEND.EXE`) — the keyboard leg

```bash
./build-keys.sh            # -> root/KEYSEND.EXE (links mTCP; same toolchain)
cd .. && ./play-host.sh &  # DOSBox #1: DOOM + boxstream 6400 + boxaudio 6401 + boxkeys-IN 6402
./run-keys.sh              # DOSBox #2: KEYSEND streams THIS box's keyboard to 10.0.2.2:6402
```

`run-keys.sh` symlinks `libslirp.dylib` and launches DOSBox #2. In the guest:
`NE2000 0x60 3 0x300` + `DHCP` (slirp lease 10.0.2.15), then
`KEYSEND 10.0.2.2 6402` connects to the host DOOM's boxkeys server, reads the
4-byte **`BXK1` greeting** (fails hard if it is wrong/missing — no silent
fallback), and starts streaming. **Type into the DOSBox#2 window to steer DOOM
on DOSBox#1.** **Local quit key: SCROLL LOCK** (rarely used by DOOM, spotted in
the ISR); on quit KEYSEND restores INT 9, closes the socket, and prints
`sent=… ring-drops=…`.

**Why INT 9, not INT 16h (true make/break):** INT 16h (BIOS) only reports key
*presses*, never releases — useless for holding a key to walk/strafe. KEYSEND
hooks **INT 9** (the hardware keyboard ISR) and reads raw **set-1 scancodes from
port 0x60**: a make is `scancode`, a break is `scancode | 0x80`, and a leading
**`0xE0`** byte marks the grey/extended keys (arrows E0 48/50/4B/4D, right
Ctrl/Alt, keypad-Enter, the Ins/Home/PgUp/Del/End/PgDn block). The ISR decodes
`(KBD_KEYS code, pressed)` and pushes it on a 128-slot lock-free **ring buffer**,
then **chains to the original INT 9** so the BIOS still does the 8042 ack, the
keyboard flags, and the EOI to the PIC — DOS keyboard state stays sane. The main
loop drains the ring and sends `BXK1` frames over mTCP; **no network I/O happens
in the ISR**. On exit the original INT 9 vector is **restored** (a TSR-style leak
would wedge the keyboard). An unmapped scancode is **dropped (counted)**, never
sent as a wrong key.

**Scancode→KBD_KEYS coverage** (`keymap_sc.h`, codes from `../boxkeys/keymap.py`,
not guessed): the four arrows (extended *and* keypad), Ctrl (fire) / Alt
(strafe) / Shift (run) — both left and right, Space (use), Enter, Esc, Tab,
Backspace, the number row 1–0, all letters, the common punctuation
(`-=[]\;',./` + backtick), F1–F10, the full keypad (digits, `* / - + . Enter`),
and the nav block. Both `0xE0`-extended and main-keyboard variants are mapped
where they differ.

**Verified end-to-end on the Mac, DOS→DOS** (`test_keysend.py`): two real
DOSBoxes — inject ENTER/DOWN/UP into DOSBox#2's emulated keyboard → its INT 9
fires → KEYSEND's hook captures the scancode → BXK1 over mTCP to host :6402 →
the host DOOM video frame (:6400) **changed (~370–390 frame bytes diff)**; a
**held DOWN** (make, wait, break) changed the frame *during the hold*, proving
the make/break key-hold leg. The host log shows `BOXKEYS: Key client connected
from 127.0.0.1` (slirp NATs the guest's KEYSEND to 127.0.0.1). Clean teardown,
no leftover processes.

## How the render works (unified B800 + font-RAM)

BOXVIEW stays in **80×25 text mode** the whole session and renders everything to
B800 — the real-Compaq display model (`../../demo/textplayer.c`), the only one
that runs on the Portable III (it has no VGA). The font lifecycle is keyed off the
BXV2 frame *kind*:

- **`'G'` graphics:** ensure the **box-glyph font** is loaded (glyph N == box
  pattern N, byte-identical to `box_encode.h` / `textplayer.c build_font`), then
  write the 2000 box char bytes straight to B800 with attribute `0x07`. The
  hardware expands byte→pixels for free — "downsampled graphics driven by the
  character conversion."
- **`'T'` text:** ensure the **ROM 8×16 font** is restored, then write the 4000
  char+attr bytes verbatim — readable text in the real font, original colours and
  box-drawing chars intact.
- A `font_state` flag (`BOX`/`ROM`) is swapped **only on an actual transition**;
  no per-frame font reload. The graphics→text transition restores the character
  table — the user's core rule — so subsequent text is never box-glyph garbage.

### Beating the `-ml` font-load landmine (solved)

mTCP forces the **large** memory model, and the earlier note in the top-level
README was that `INT 10h AX=1110h` came up blank under `-ml` (hence the old
mode-13h fallback). BOXVIEW now loads the font two ways, both large-model-safe:

1. **Direct VGA font-plane upload (the primary mechanism).** `vga_load_font()`
   writes the 256×16 glyphs into **character-generator plane 2** at A000 by hand,
   using the standard VGA sequence (Sequencer sync-reset + map-mask=plane2 +
   sequential addressing; Graphics-controller read-map=2 + A000 window), then
   restores the normal text addressing. This is exactly what the BIOS does
   internally — it needs **no BIOS far buffer pointer at all**, so it is immune to
   the large-model `ES:BP` subtlety that made `AX=1110h` blank.
2. **`INT 10h AX=1110h` with a correct far `ES:BP`** (belt-and-braces): the font
   buffer's **real** far address is passed as seg-in-AX / off-in-DX via
   `FP_SEG(fp)`/`FP_OFF(fp)` (mirroring `textplayer.c load_font`) — the
   large-model-correct form (a near/DS-relative `BP` is what came up blank
   before). This keeps the BIOS `font_tables[]` pointer tracking our glyphs too.

The ROM font is restored on graphics→text with **`INT 10h AX=1114h`** (load ROM
8×16, block 0) — pure BIOS, no buffer. **Verified end-to-end** (`test_boxview.py`,
instrumented `-dBVLOG` build): across TEXT→GRAPHICS→TEXT cycles, every `'G'` frame
showed `font=BOX` with box-pattern char codes in B800, every `'T'` frame showed
`font=ROM` with the real marker ASCII, and each graphics→text transition restored
the ROM font (text readable, not box garbage).

## Gotchas (hard-won here)

- **Use a *generic* NE2000 packet driver, not `picomem/drivers/NE2000.COM`.**
  The PicoMEM one is hardware-specific (`Error: PicoMEM Not Detected`) and won't
  bind to DOSBox's emulated card. The generic Crynwr `NE2000.COM` (same v11.4.3,
  no PicoMEM probe) works at `0x60 3 0x300`.
- **`libslirp.dylib` must be loadable** or NE2000 silently disables itself
  (`SLIRP: Failed to load libslirp library` → `setting 'ne2000' to 'off'`). The
  from-source dosbox doesn't bundle it; `run-recv.sh` symlinks Homebrew's copy
  into `<bindir>/lib/` and sets `DYLD_LIBRARY_PATH`.
- **slirp NATs guest→host**, so the host server sees the receiver connect from
  `127.0.0.1` (indistinguishable from a local probe). The host is reached at the
  slirp gateway alias **10.0.2.2**; the guest gets **10.0.2.15** via slirp DHCP.
- **Large model + the text-mode box font — SOLVED** (see "Beating the `-ml`
  font-load landmine" above). The blank screen was a wrong `ES:BP` far pointer
  under `-ml`; BOXVIEW now uploads the font by a **direct VGA plane-2 write**
  (needs no BIOS buffer pointer) plus an `AX=1110h` call with a correct
  `FP_SEG`/`FP_OFF` far pointer, and restores the ROM font with `AX=1114h`. The
  receiver is now the unified B800 model, not mode 13h. `boxtest.c` (built `-ml`)
  still isolates the font/VGA render path from the network if you need it.

### Audio receiver (`SBPLAY.EXE`) specifics

- **8-bit auto-init DMA double-buffer.** The DMA cycles a `2×HALF` (HALF=4096)
  buffer forever; the DSP raises an IRQ at each HALF boundary; on each IRQ the
  just-finished half is refilled from the socket. The 286 only moves bytes
  net→RAM — the SB/DAC does the conversion.
- **The whole `2×HALF` buffer must sit in one 64 KB physical page** (auto-init DMA
  wraps the region). `align_dma_buffer()` over-allocates `dma_raw` and places the
  window so it never crosses a boundary.
- **8-bit unsigned mono only.** That's the wire default and SB's native 8-bit DMA
  format (silence = 0x80) — bytes go straight to DMA. 16-bit/stereo are **rejected
  with a clear message**, not silently down-converted.
- **SB time constant ≠ exact rate** (cmd 0x40). 11025 Hz plays at ~11111 Hz (~1%);
  measured 440→435 Hz round-trip. Chosen for **compatibility** (works on any SB,
  matters for the low-compat PicoMEM) over SB16's exact cmd 0x41. The drift is
  self-correcting via the sender's drop-oldest; underruns are counted + printed.
- **IRQ 5, not 7** (avoids spurious-IRQ7 handling). `SBPLAY` reads the real
  base/IRQ/DMA from the `BLASTER` env var DOSBox/PicoMEM export.
- **Verified in DOSBox only.** On the real Compaq this needs a PicoMEM **with a DAC**
  and its (low-compat) SB emulation; a bare PicoMEM has only the PC speaker.

### Key sender (`KEYSEND.EXE`) specifics

- **INT 9 hook chains to the BIOS — don't own the hardware.** KEYSEND only
  *observes* the scancode at port 0x60 then `_chain_intr`s to the original INT 9,
  so the BIOS still acks the 8042, updates keyboard flags, and EOIs the PIC.
  Owning the IRQ (not chaining) wedges DOS keyboard state. On exit the original
  vector is **restored** with `_dos_setvect` — a TSR-style leak would brick the
  keyboard.
- **No network I/O in the ISR.** The ISR only decodes + pushes onto a 128-slot
  lock-free ring (ISR=producer/head, main=consumer/tail; single-byte index
  updates are atomic on the bus). The main loop drains the ring and does all
  `mtcp_send`/`mtcp_drain`. Mirrors the host side's "marshal to one thread" rule
  (there it's worker→emulation thread; here it's ISR→main loop).
- **Drop-on-full, drop-on-unmapped — never a wrong key.** A full ring drops the
  event (counted, printed as `ring-drops`). An unmapped scancode (`KBD_NONE`) is
  dropped, not sent as some other key — no silent wrong-key fallback.
- **`boxkeys` (the injection server used by the test) binds on the HOST, not the
  guest.** DOSBox's `TCPServerSocket` listens on the dosbox *process's* host
  sockets, NOT through the emulated NE2000/slirp. So the test connects to
  `127.0.0.1:6502` **directly** — a slirp `tcp_port_forwards` to it is a dead end
  (parses fine, but forwards into the guest where nothing listens). KEYSEND's
  *outbound* connection is the slirp path (guest → `10.0.2.2:6402`).
- **Combining BOXVIEW + SBPLAY + KEYSEND in one DOSBox#2 = NOT done.** Each is a
  separate foreground `.EXE` with its own blocking mTCP loop, and DOS is
  single-tasking — you can run only one as the foreground program at a time. The
  **keyboard leg is fully proven on its own** (above). A true combined thin-client
  would need **one** program owning all three sockets and pumping them
  cooperatively (a DOS analogue of `../boxclient/boxclient.py`): mode-13h render +
  SB auto-init DMA refill + the INT 9 ring drain, all interleaved in one main
  loop, sharing one mTCP stack with three sockets (`TCP_MAX_SOCKETS` would need
  raising from 1). That merge is future work; this pass delivers the missing
  keyboard sender and verifies it end-to-end DOS→DOS.
- **Verified in DOSBox only.** On the real Compaq, INT 9 + port 0x60 are the
  standard AT keyboard path (this is *more* portable than the A/V side, which
  needs a DAC), but it is **untested on hardware** — the PicoMEM NE2000-over-WiFi
  realities in the top-level README apply to the mTCP transport.
