# boxaudio — virtual sound card (audio sender) for DOSBox

The audio companion to `../boxstream`. A DOSBox-internal `[boxaudio]` device that
streams the emulated machine's sound to any TCP client, so the powerful host runs
the program and the thin Compaq target only plays it back — no compute wasted on
the 286, audio synchronous with the box-page video.

## Why tap the master mix (not the Sound Blaster)

Intercepting SB DSP/DMA register writes would be (a) Sound-Blaster-specific and
(b) only *playback instructions* — re-synthesising them on the target is exactly
the compute we're avoiding. Instead `box_audio.cpp` hooks `mix_samples()` in
`src/audio/mixer.cpp`, right after the point DOSBox converts the **fully-mixed
master output** to int16 for WAV capture. That single tap carries **every** source
already mixed and resampled — Sound Blaster, OPL/AdLib, PC speaker, GUS, CD audio,
Covox — so it "works in general", proven with a PC-speaker tone as easily as SB.

## Pipeline (mixer thread → worker thread)

```
mix_samples() ──(interleaved L/R float, int16 range, source_rate_hz)──► SubmitMaster
   mixer thread:  downmix → one-pole anti-alias LPF → linear resample → requantise
                  → append wire bytes to a PACED FIFO (bounded ~1 s)
   worker thread: accept clients (send 12-byte BXA1 header) → drain FIFO → TCP
```

**Audio is not video.** The video card is latest-wins (drop stale pages, fine).
Audio gaps click, so this is a real FIFO: on overflow it drops the **oldest** bytes
(a forward skip, logged) to bound latency — it never grows unboundedly and never
silently stalls. When no client is connected the mixer-thread hook does nothing.

## Wire format

12-byte header on connect: magic `BXA1`, `u32` rate (LE), `u8` bits, `u8` channels,
2 reserved — then continuous raw PCM. 8-bit is **unsigned** (0x80 silence), 16-bit
is **signed LE**, stereo interleaved L,R. Matches Sound Blaster DMA so the receiver
(`../dos/sbplay.c`) feeds bytes straight to the card. Defaults: 8-bit mono 11025 Hz
(lowest cost — easiest on the 286 + NE2000-over-Wi-Fi), all configurable.

## Files

```
box_audio.{h,cpp}   the module (built into dosbox src/hardware/boxaudio by ../build.sh)
player.py           zero-dep reference client: header parse + WAV record + live VU
tests/run_tests.py  header/format + 440 Hz PC-speaker tone capture (TONE.COM)
tests/tone.asm      the tone generator (nasm); TONE.COM committed so tests need no nasm
```

See `../README.md` (Audio streaming) for config + quick start, and `../dos/README.md`
for the receiver and the all-on-Mac round-trip test.
