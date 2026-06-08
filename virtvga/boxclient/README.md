# boxclient — the unified remote-play client (Computer 2)

Final integration of the three independent streams into **one playable
experience**. Computer 1 (a Mac) runs **one** patched DOSBox that simultaneously
streams **video + audio out** and accepts **keystrokes in**; Computer 2 runs
**one** client that shows the video, plays the audio, and forwards the keyboard —
so you can actually play DOOM remotely.

```
  Computer 1 (host)                         Computer 2 (client)
  one patched DOSBox                         one boxclient
  demo/doom-all.conf                         pygame window
    [boxstream] 6400  video box-pages  ───►  decode 160x100 -> upscale -> blit
    [boxaudio]  6401  mixed PCM        ───►  ffplay (BXA1 -> raw PCM)
    [boxkeys]   6402  make/break  ◄───────── KEYDOWN=make / KEYUP=break
    FDOOM13H -config DOOMSND.CFG -forceSound
```

These are **host-side TCP servers bound to all interfaces** — the client connects
**directly** over the LAN. There is **no slirp / NE2000 / in-emulator
networking** here (that was only for the in-DOSBox receiver in `virtvga/dos/`).

## Two clients

### `boxclient.py` — graphical, pygame, PLAYABLE (primary)
One pygame window, three threads (video 6400, audio 6401, keys 6402).
- **Video:** 2000-byte box pages → 160×100 mono bitmap (the exact viewer.py
  cell-bit layout: `bit = row*2 + col`, row 0..3 col 0..1), nearest-neighbour
  integer upscale (default ×4 → 640×400), **latest-wins** (stale frames dropped,
  matching the sender).
- **Audio:** parse the 12-byte `BXA1` header, pipe raw PCM to `ffplay` sized from
  the header — the proven `player.py --live` path. Torn down on exit.
- **Keys — the playability win:** pygame `KEYDOWN` → **make** (flags bit0=1),
  `KEYUP` → **break** (flags=0). Because pygame sees key-**release**, holding a
  key **walks/strafes for real**. Keysyms map to `KBD_KEYS` codes via the real
  `boxkeys/keymap.py` table (arrows, ctrl, alt, shift, space, enter, esc, tab,
  letters, numbers, a few symbols).
- **Quit:** window close or **Ctrl-Q** closes all sockets + kills ffplay.
  (Esc is *forwarded to DOOM*, so it is not the client quit key.)

Install the one client-only dep with Apple's python (Homebrew 3.14 is broken):
```sh
/usr/bin/python3 -m pip install pygame
/usr/bin/python3 boxclient.py --host <mac-ip> [--scale 4]
```

### `boxclient_tty.py` — zero-dep terminal, SSH-friendly (fallback)
One terminal: a render thread draws box pages as **Braille** (reuses
`viewer.render`), an `ffplay` subprocess plays the audio (same `--live` path),
and the main loop reads raw stdin and forwards keys as **taps** (reuses
`keysend.Sender` + `keysend.run_loop` verbatim).
```sh
/usr/bin/python3 boxclient_tty.py --host <mac-ip>
```

### Key-hold vs tap — why both clients exist (honest)
A **TTY delivers only key presses, never releases**, so the terminal client can
only **tap** (make + a short timed break); holding Up just auto-repeats taps with
gaps you feel when strafing. The **pygame** client sees `KEYUP`, so it sends a
real **make on press / break on release** — true sustained hold. The boxkeys
protocol always supported hold; only a GUI sender can drive it.

## Files
| File | What |
|---|---|
| `boxclient.py` | graphical pygame client (video+audio+keys, true key-hold) |
| `boxclient_tty.py` | zero-dep terminal client (braille + ffplay + key taps) |
| `_common.py` | shared glue: imports viewer/player/keymap (single source of truth) + `decode_frame_to_pixels` (160×100 from the viewer.py bit layout) |
| `tests/run_tests.py` | headless integration test (video non-blank + audio non-silent + key-causes-frame-change) |
| `screenshot_doom.png` | evidence: a decoded live DOOM frame (×4, 640×400) |

## Verify (loopback, this one Mac)
```sh
# host (background): start the one DOSBox with all three streams
virtvga/play-host.sh &
# integration test: launches its own DOSBox copy and proves all three streams
/usr/bin/python3 virtvga/boxclient/tests/run_tests.py
```
The test FAILS HARD (no soft passes): video must decode to a realistic mix of
set/clear pixels, audio must not be pure silence (reuses `player.peak_rms`), and
an injected ENTER must change the video frame (before/after diff = keys reaching
DOOM in-game).

## Honest real-hardware caveat
This is **DOSBox-on-Mac streaming**, not the real Compaq's own I/O. The client
controls (and views/hears) the **emulated** DOOM on the Mac. Driving the real
Portable III's video/keyboard/sound is a separate, partly-unsolved path (see the
top-level README: real-hardware audio needs a PicoMEM DAC; the real keyboard is
the unrelated `bridge/` FTP-mailbox path, not boxkeys).
