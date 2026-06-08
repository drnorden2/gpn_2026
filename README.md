# Compaq Portable III — Streaming Thin Client

A [1987 Compaq Portable III](https://en.wikipedia.org/wiki/Compaq_Portable_III)
(80286, amber gas-plasma) running as a live streaming thin client — receiving
DOOM video, audio, and keyboard control over Wi-Fi — at 12+ fps on the real hardware.

No working floppy drive. No VGA. No TCP video (that deadlocked the 286 in 53 s).
Just a PicoMEM ISA card, a Sound Blaster AWE32, and a custom UDP streaming stack
built from scratch for an 8 MHz machine.

<table>
<tr>
<td align="center" width="50%">
<img src="docs/demo.gif" alt="DOOM streaming live to a real Compaq Portable III"><br>
<sub>DOOM — live UDP stream, 3-level amber shading, CLAHE local contrast</sub>
</td>
<td align="center" width="50%">
<img src="docs/mxhs.gif" alt="Matrix scene rendered with 128-glyph half-font and captions"><br>
<sub>Matrix scene — 128-glyph half-font mode with amber overlay captions</sub>
</td>
</tr>
</table>

---

## What this project built

**A complete streaming pipeline from a Mac to a 40-year-old plasma display:**

- **DOSBox virtual graphics + audio + keyboard cards** — three C++ modules that
  intercept DOSBox's internal render/mix/key paths and stream them out over TCP/UDP.
  One patched DOSBox instance streams video (UDP), audio (TCP), and accepts
  keyboard input (TCP) simultaneously.

- **`BOXALL.EXE`** — a single cooperative DOS program for the Compaq that connects
  all three streams at once, renders shaded amber video via the plasma's char-gen RAM
  (port 23C6h), plays audio through a Sound Blaster AWE32 via 8-bit DMA, and
  forwards raw AT scancodes back to the Mac. Built for 286 (-2 flag, not -3) with
  the mTCP stack.

- **The UDP fix** — TCP froze the 286 in exactly 53 seconds (zero-window deadlock
  with no way to send a window-update ACK). Switching video to UDP unlocked stable
  delivery: 12.7 fps video + audio, measured live on the real hardware.

- **3-level amber shading** — the plasma renders three brightness levels via the
  `23C6h` half-intensity register. The streaming encoder applies block-truncation
  coding in linear light, capped at the three hardware levels (off / dim / full),
  with CLAHE local contrast to lift dark DOOM corridors. Polarity confirmed on real
  glass.

- **Offline movie player** — a modular 1-bit / 3-level conversion pipeline (14
  dithers, global tone, temporal stability) encodes any video into the 160×100
  amber box-pixel format. The DOS player (`TEXTPLAY.EXE`) runs at ~164 fps by
  reprogramming the char-gen RAM once and writing 2000 bytes per frame.

- **FastDoom MODE_CPQ** — a custom text-mode backend for FastDoom that renders DOOM
  at 160×100 directly to 80×25 B800 text VRAM using CP437 density characters and
  an amber attribute LUT. E1M1 renders visibly in DOSBox-X.

- **Remote control loop** — an FTP-mailbox agent that lets a Mac script deploy and
  run DOS commands on the Compaq over Wi-Fi with no serial connection. Used to
  iterate hardware calibration in the field.

---

## Full technical documentation

See **[PROJECT_LOG.md](PROJECT_LOG.md)** for:
- Complete build instructions (DOSBox patch, DOS clients, FastDoom)
- Step-by-step Compaq + PicoMEM setup
- Network setup, AWE32 / UNISOUND, file sharing
- All hardware gotchas (286 opcode traps, UDP buffer sizing, plasma polarity, etc.)
- Conversion framework findings
- Repository layout

---

## License

**MIT** — see [LICENSE](LICENSE).  
Third-party components (mTCP, PicoMEM drivers, FastDoom, DOSBox-staging) are not
bundled; see [NOTICE](NOTICE) for what you need and where to get it.
