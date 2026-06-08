# Compaq Portable III — Thin Client & Retro Demo Platform

Stream DOOM to a 1987 Compaq Portable III over Wi-Fi — video at 12+ fps,
audio, and full keyboard control — rendered in amber on the original gas-plasma
display. All software runs on an 80286 with no FPU and no VGA; the display is
driven through the machine's CGA-style text mode and char-gen RAM.

The platform has three independent layers you can use separately or together:

1. **Streaming thin client** (`virtvga/`) — a patched DOSBox on the Mac streams
   video, audio, and keyboard over Wi-Fi; the Compaq runs a single DOS client
   (`BOXALL.EXE`) that receives and displays everything live.
2. **Offline movie player** (`demo/`) — encode any video into the 160×100 amber
   box-pixel format and play it from the SD card on the Compaq.
3. **FastDoom MODE_CPQ** (`virtvga/doom-wireframe/`) — a custom text-mode DOOM
   backend for the Compaq's 80×25 plasma, rendering at ~12 fps natively.

The Compaq boots MS-DOS 6.22 from an SD card served by a
[PicoMEM](https://github.com/FreddyVRetro/ISA-PicoMEM) ISA card — no working
floppy drive required.

---

## Screenshots

| FastDoom MODE_CPQ (DOSBox-X preview) | Streaming client — boxclient.py |
|---|---|
| ![FastDoom CPQ text mode](virtvga/doom-wireframe/screenshot_game.png) | ![boxclient streaming](virtvga/boxclient/screenshot_doom.png) |

---

## Repository layout

```
virtvga/
  boxstream/        C++ DOSBox module — virtual graphics card (video sender)
  boxaudio/         C++ DOSBox module — virtual sound card (audio sender)
  boxkeys/          C++ DOSBox module — keyboard receiver (keys-in)
  boxclient/        Mac Python client (pygame + tty fallback)
  dos/              DOS C clients: boxall.c · boxview.c · sbplay.c · keysend.c
  doom-wireframe/   FastDoom MODE_CPQ backend (i_cpq.c) + Dockerfile
  build.sh          Reproduces the patched DOSBox from scratch
  demo/             DOSBox conf files and run scripts

demo/
  convert/          Modular image→1-bit conversion framework (14 dithers)
  caption/          Captioned movie pipeline (half-font inversion)
  bench/            Automated rendering-quality benchmark (Ollama-based)
  textplayer.c      Fast text-mode player (~164 fps on the 286)
  playcpq.c         On-hardware player (char-gen RAM + vsync)
  encode_stable.py  Offline mono encoder (stable-video profile)
  encode_shaded.py  Offline shaded encoder (3-level amber)

bridge/
  compaq_ctl.py     Mac-side DOS remote control loop (FTP mailbox)
  agent/AGENT.BAT   On-DOS polling agent
  ftp_server.py     Mac-side FTP server (pyftpdlib)

showcase/           Showcase GIF renderer (real Compaq photo composite)
picomem/            PicoMEM drivers (GPL-2.0) + mTCP tools (GPL-3.0)
concepts/           Architecture notes, licensing plan, half-font spec
docs/               VIDEO.md · CONCEPT.md · LIMITS.md
```

---

## Part 1 — Streaming: Turn the Compaq into a Thin Client

The streaming system (`virtvga/`) converts any Mac DOSBox session into a
real-time broadcast. One patched DOSBox runs the game; the Compaq connects
over Wi-Fi and renders it live on the plasma.

### The three streams

| Stream | Direction | Port | Protocol | What it carries |
|---|---|---|---|---|
| **Video** | Mac → Compaq | 6403 UDP | BXV2/BXVU | 160×100 box-pixel frames (1-bit mono, 3-level shaded, or text) |
| **Audio** | Mac → Compaq | 6401 TCP | BXA1 | 8-bit unsigned mono PCM (11025 Hz by default) |
| **Keyboard** | Compaq → Mac | 6402 TCP | BXK1 | Raw AT scancode make/break events |

Video uses UDP — the only transport that doesn't deadlock an 8 MHz 286
(TCP's zero-window problem freezes the session in ~53 s on the real hardware;
UDP simply drops late frames and keeps going).

### Prerequisites

**Hardware**
- Compaq Portable III (80286) with a [PicoMEM](https://github.com/FreddyVRetro/ISA-PicoMEM) ISA card
- A Sound Blaster card in the Compaq (tested: AWE32 CT3600) for audio playback
- Mac (Apple Silicon or Intel) to act as the host

**Software — Mac**
- [Homebrew](https://brew.sh): `brew install mtools dosbox-x`
- Docker (for building the DOS clients with Open Watcom)
- Python 3: `/usr/bin/python3 -m pip install pygame sounddevice pyftpdlib numpy pillow`

**Software — Compaq (user-supplied)**
- MS-DOS 6.22 (or FreeDOS) installed on the PicoMEM SD card
- [UNISOUND.COM](https://github.com/JazeFox/Unisound) — required to initialize the AWE32
  on a 286 (Creative's `CTCM` needs a 386 and won't run on the Portable III)

### Step 1 — Build the streaming host

```sh
cd virtvga
./build.sh      # clones dosbox-staging, applies our patch, compiles (~5 min)
```

`build.sh` produces a patched `dosbox` binary in `virtvga/build/bin/`.
It pins a specific dosbox-staging tag — no internet needed after the first run.

### Step 2 — Get DOOM (user-supplied)

The demo configuration runs FastDoom via DOSBox on the Mac. You need:

- `doom1.wad` — the DOOM shareware data file (id Software; obtain through
  official id/Bethesda channels). Place it in `virtvga/demo/`.
- The FastDoom binaries (`FDOOM13H.EXE`, `FDOOM.EXE`) — build them:

```sh
cd virtvga/doom-wireframe
# FastDoom is a git submodule:
git submodule update --init --recursive

docker build -t watcom-dos .
docker run --rm \
  -v "$(pwd)/FastDoom":/src -w /src/FASTDOOM \
  watcom-dos \
  sh -c "wmake fdoom.exe EXTERNOPT='-dMODE_13H' 2>&1"
# Copy the result to virtvga/demo/FDOOM13H.EXE
```

### Step 3 — Build the DOS client (BOXALL)

```sh
cd virtvga/dos
./build-all.sh          # plain build (for DOSBox testing)
BOXALL_DEFS=-dCPQ ./build-all.sh   # plasma build (for the real Compaq)
```

`-dCPQ` switches font upload from the VGA path (DOSBox-only) to the
Compaq's char-gen RAM via port `23C6h` — the hardware-verified mechanism.
The result is `virtvga/dos/root/BOXALL.EXE`.

Open Watcom runs in Docker (the same `watcom-dos` image used for FastDoom).

### Step 4 — Set up the network

The Compaq's PicoMEM joins Wi-Fi as a **client** (WPA2; 2.4 GHz only).
The easiest shared subnet: **iPhone hotspot with Maximize Compatibility ON**
(forces the hotspot to 2.4 GHz). Join both the Mac and the Compaq's PicoMEM
to the same hotspot; both land on `172.20.10.x` and can reach each other.

Put the SSID + password in the card's `WIFI.TXT` (plain ASCII, LF line endings):
```
MyHotspotName
MyPassword
```

At the DOS prompt, bring up networking:
```
C:\> NET          (loads PM2000 packet driver + DHCP)
C:\> PING 172.20.10.11   (verify you can reach the Mac)
```

### Step 5 — Start the Mac host

```sh
cd virtvga
./play-host-shaded.sh      # prints the Mac's LAN IP + the Compaq command
```

This launches the patched DOSBox headless with:
- `boxstream_shaded = true` → 3-level amber video over UDP port 6403
- `boxaudio` → PCM audio on TCP port 6401
- `boxkeys` → keyboard receiver on TCP port 6402
- `SDL_AUDIODRIVER=dummy` — mandatory for correct audio timing
  (without it the mixer runs at ~84% real-time and audio drifts)

To preview the stream on the Mac itself (no Compaq needed):
```sh
/usr/bin/python3 virtvga/boxclient/boxclient.py --host 127.0.0.1
```

### Step 6 — Run BOXALL on the Compaq

Transfer `virtvga/dos/root/BOXALL.EXE` to the Compaq via FTP (see
*File sharing* below) or by copying it into the SD card image with `mtools`.

```
C:\> BOXALL 172.20.10.11 6403 6401 6402
```

BOXALL connects all three streams at once:
- Receives shaded video frames over UDP and writes them to the plasma (via 23C6h char-gen RAM)
- Receives audio PCM over TCP and plays through the AWE32's SB DMA path
- Captures raw AT scancodes from port 0x60 (INT 9 hook) and forwards them to the Mac

**SCROLL LOCK** quits. The Mac's DOSBox responds to the Compaq's keyboard in real time.

#### AWE32 setup (one-time, per session)

The Creative `CTCM` PnP configurator requires a 386 and **will not run** on the 286.
Use [UNISOUND.COM](https://github.com/JazeFox/Unisound) instead — it is 8086/286-compatible:

```
C:\> SET BLASTER=A220 I5 D1 H5 P330 E620 T6
C:\> UNISOUND
```

UNISOUND reports `PnP card found: [CTL0044] Creative SB32 PnP`, programs the card,
and initializes the EMU8000. Verified on the real Portable III (2026-06-07).

### Tuning

| Setting | Location | Effect |
|---|---|---|
| `boxstream_udp_fps` | `doom-shaded.conf` | UDP frame rate cap. **20 fps** is the measured sweet spot for the 286's NE2000 (30 fps overruns the receive ring). |
| `boxstream_shade_gamma` | `doom-shaded.conf` | Brightness of the shaded output. Lower = brighter. Default 42. Tune live on the plasma. |
| `boxstream_clahe` | `doom-shaded.conf` | CLAHE local contrast before shading. Lifts dark DOOM corridors. Default clip 300. |

### Generic remote DOS desktop

`virtvga/demo/dos-remote.conf` starts DOSBox with no auto-game, so the Compaq
shows a live DOS prompt over the streaming link. Text frames render as ROM ASCII;
graphics frames switch to box-pixel mode automatically. **Hardware-confirmed**
(2026-06-08): typed `LOOPSHAD` on the Compaq → DOSBox started shaded DOOM →
audio played → quit → back to readable text prompt.

```sh
# Mac:  SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy virtvga/build/bin/dosbox \
#         --conf virtvga/demo/dos-remote.conf
# Compaq:  BOXALL <mac-ip> 6403 6401 6402
```

---

## Part 2 — Compaq Setup (PicoMEM + DOS 6.22)

### SD card layout

Format the card **FAT32, MBR** (the PicoMEM's FatFs wants FAT32, not exFAT):

```
/FLOPPY/
  DOS622.img      MS-DOS 6.22 boot floppy (CD-driver line removed)
  PMNET.img       Network/tools floppy (PM2000 + mTCP + PicoMEM drivers)
/HDD/
  hd504.img       Bootable DOS 6.22 hard-disk image (504 MB, FAT16)
/NET/  /DRIVERS/  PicoMEM drivers + mTCP (raw)
```

### Building the bootable disk image

The image is **not tracked** (it embeds MS-DOS). Rebuild it from your own
MS-DOS 6.22 install media and our configuration files:

1. `dd if=/dev/zero of=hd504.img bs=1m count=504`
2. Partition: `mpartition -I p:` + `mpartition -c -a -T 0x06 p:` (type **0x06**, not 0x0E)
3. Format: `mformat -v DOS622 p:`
4. Boot a DOS 6.22 floppy in dosbox-x with the image as C: and run `SYS C:`, then `FDISK /MBR`
5. Populate with `mcopy`: `C:\DOS`, `C:\NET`, `CONFIG.SYS`, `AUTOEXEC.BAT`
6. Verify in dosbox-x with `cputype=auto` (strict `286` throws invalid-opcode floods)

### PicoMEM boot procedure

1. Write the image to `/HDD/hd504.img` on the card.
2. Insert the PicoMEM, power on.
3. Press **S** at the PicoMEM prompt → HD Drive 0 = `hd504.img`, Boot Code = **On**.
4. Run Compaq `SETUP.EXE` (from your SETUP disk): Fixed Disk = **None**
   (the PicoMEM serves the disk via its own INT 13h; the Compaq CMOS must claim no drive).
5. Power-cycle → boots to `C:\>`.

### Networking

```
C:\> NET     (loads PM2000 packet driver at int 0x60, then DHCP)
```

Drivers are on the image at `C:\NET\`. The packet driver is `PM2000.COM`
(from [FreddyVRetro/ISA-PicoMEM](https://github.com/FreddyVRetro/ISA-PicoMEM), GPL-2.0).
mTCP tools (`DHCP`, `PING`, `FTP`) are from
[Michael Brutman's mTCP](http://brutmanlabs.org/mTCP/), GPL-3.0.

### Wi-Fi connectivity

The PicoMEM Pico W is a **2.4 GHz client only** — it cannot host an access point.

- **iPhone hotspot:** Settings → Personal Hotspot → **Maximize Compatibility = ON**
  (forces 2.4 GHz; the Pico W cannot see 5 GHz). This gives a `172.20.10.x` subnet
  shared by all connected devices, including the Mac.
- Put `SSID` on line 1 and `password` on line 2 of `WIFI.TXT` on the card root.
  Plain ASCII, LF line endings, no BOM.

### File sharing — Mac ↔ Compaq via FTP

```sh
sudo /usr/bin/python3 ftp_server.py     # port 21, user compaq/compaq, serves ~/compaq-share
```

On the Compaq: `FTP <mac-ip>` → `get BOXALL.EXE`. Drop files into `~/compaq-share`
for the Compaq to pull. macOS SMB is SMB2/3-only; DOS's NetBIOS/SMB1 won't work —
FTP is the practical Mac↔DOS file bridge.

### Updating a file in the disk image (without rewriting 504 MB)

```sh
export MTOOLSRC=/tmp/mtoolsrc
printf 'drive p: file="%s" partition=1 cylinders=1024 heads=16 sectors=63 mformat_only\n' \
  "$(pwd)/picomem/images/hd504.img" > $MTOOLSRC

mcopy -o virtvga/dos/root/BOXALL.EXE p:BOXALL.EXE
mdir p:BOXALL.EXE    # verify

# Then push to the card:
diskutil mount disk8s1
# ... set up card mtoolsrc and mcopy similarly, then:
diskutil unmount /Volumes/PICOMEM
```

Always use `diskutil unmount` (not `eject`) — `eject` powers down the reader
and it often won't re-detect without a physical re-insert.

---

## Part 3 — Offline Movie Player (`demo/`)

### The display model

The Compaq's plasma is not a VGA display. The fast path is **text mode**:
reprogram the 256 char-gen RAM glyphs (via port `23C6h` bit 3) to the 64 box
patterns, then a frame is just 2000 byte writes to `B800:0000` — achieving
**~164 fps** on an emulated 286. Verified on the real hardware with `demo/calib.c`
→ `CALIB.EXE`.

The plasma supports **3 brightness levels** via the attribute byte in
`23C6h` half-intensity mode (port bits 5–7 = 4):
- `0x00` — off (black)
- `0x07` — full brightness (attribute bit 3 = 0, **full**)
- `0x0F` — half brightness (attribute bit 3 = 1, **dim**)

The intensity bit **dims** in half-intensity mode (opposite to normal CGA).
This was confirmed on the real plasma and must not be reversed.

### Movie format

`MOVIE.BIN` / `*.SHD` / `*.MON` / `*.CAP` use the `PXM1` header:
`"PXM1"` + `u16 frame_count` + `u16 frame_bytes` (2000 = mono, 4000 = shaded/captioned).

### Encoding

```sh
cd demo

# Mono (1-bit, stable-video profile — best for motion):
/usr/bin/python3 encode_stable.py vstable source_frames

# Shaded (3-level amber, for static/slow content):
/usr/bin/python3 encode_shaded.py source_frames matrix_shaded 0.10 0.82 0.60
```

Put the resulting `.BIN` / `.SHD` / `.MON` in `demo/dosroot/` and deploy to `C:`.

### Conversion framework (`demo/convert/`)

A modular pipeline with 14 dithers, configurable at every stage:

```sh
/usr/bin/python3 run_convert_test.py    # self-test + A/B contact sheets in build/sheet_*.png
```

**Key findings:**
- Process in **linear light** — the single biggest quality improvement (free)
- For video, use a **static ordered dither** (Bayer8), not error-diffusion
  (FS/Jarvis boil frame-to-frame in motion)
- For stills, DBS (Direct Binary Search) is the quality ceiling
- **Global tone curve** across the clip prevents per-frame brightness pumping

Recommended profiles: `stable_video` (motion) · `legible` (title/HUD) · `max_dbs` (hero stills)

### Captioned movies (`.CAP`)

The half-font scheme puts box glyphs in slots 128–255 and leaves 0–127 as ROM ASCII,
so live text can overlay the box image in a single frame. See `demo/caption/`.

```sh
/usr/bin/python3 demo/encode_captioned.py source_frames output.cap captions.txt
```

### Playing on the Compaq

`TEXTPLAY.EXE` (built from `demo/textplayer.c`) scans `C:` for `*.SHD`, `*.MON`, `*.CAP`
and presents a menu. Key: the file extension **declares** the playback mode;
the header `frame_bytes` field must match or the file is rejected.

---

## FastDoom MODE_CPQ (`virtvga/doom-wireframe/`)

A custom `I_FinishUpdate` for FastDoom renders at **160×100** into a backbuffer,
maps each 2×4 pixel block to a CP437 density character with an amber attribute,
and writes 2000 words to `0xB8000`. This is the fastest DOOM can run on this
machine: 4× fewer pixels to render, 32× cheaper blit (text vs. graphics VRAM).

**Status:** E1M1 renders correctly in DOSBox-X (walls, ceiling, floor, depth).
The status bar is disabled (it tries to blit a 320-wide patch into the 160-wide
buffer → hang).

### Build

```sh
cd virtvga/doom-wireframe

# 1. Pull the FastDoom source (git submodule, pinned to tag 1.2.1)
git submodule update --init FastDoom

# 2. Apply our MODE_CPQ modifications and copy the new backend files
git -C FastDoom apply ../fastdoom-cpq.patch
cp i_cpq.c i_cpq.h FastDoom/FASTDOOM/

# 3. Build the Docker image (Open Watcom + NASM toolchain)
docker build -t watcom-dos .

# 4. Compile FDOOMCPQ.EXE (MODE_CPQ: 160x100, text-mode backend)
docker run --rm \
  -v "$(pwd)/FastDoom":/src -w /src/FASTDOOM \
  watcom-dos \
  sh -c "wmake fdoom.exe EXTERNOPT='-dMODE_CPQ -dSCREENWIDTH=160 -dSCREENHEIGHT=100' NASMOPT='' WCCOPTS='' 2>&1"
# Place doom1.wad in dos/ and run via dosbox_cpq_interactive.conf
```

`fastdoom-cpq.patch` contains all modifications to existing FastDoom files.
`i_cpq.c` and `i_cpq.h` are our new files (the complete CPQ rendering backend).

### Run in DOSBox-X

```sh
cd virtvga/doom-wireframe/dos
# Place doom1.wad here first
/opt/homebrew/bin/dosbox-x -conf dosbox_cpq_interactive.conf
```

Use `/opt/homebrew/bin/dosbox-x` — the regular DOSBox from `/Applications` does not
support DOS4GW. Config must have `machine=svga_s3`.

---

## Building Everything from Source

### DOSBox-staging patch (the streaming host)

```sh
cd virtvga
./build.sh        # clones dosbox-staging, applies patch, compiles
```

Requires: Homebrew `cmake`, `sdl2`, `sdl2_net`, `libslirp`, `opusfile`, `fluidsynth`.
`run-recv.sh` symlinks Homebrew's `libslirp.dylib` into the build's `lib/` — required
or DOSBox-staging silently disables NE2000/slirp networking.

### DOS clients (Open Watcom via Docker)

The DOS clients link against the mTCP source tree (GPL-3.0, not included).
Download it first:

```sh
# Download mTCP source from http://brutmanlabs.org/mTCP/
# Extract so that virtvga/dos/mtcp/mTCP-src_2025-01-10/ exists.
```

Then build:

```sh
cd virtvga/dos
./build-all.sh                    # builds BOXALL (DOSBox-compatible)
BOXALL_DEFS=-dCPQ ./build-all.sh  # builds BOXALL for the real Compaq plasma
```

All DOS clients are built with **`-ml -2`** (large memory model, 286 target).
Using `-3` instead emits 386-only instructions that hang the 286 instantly — this
cost a full debugging session before it was caught. The DOSBox tests pass with
either flag (DOSBox is a 386+), so only real-hardware tests reveal the problem.

### Python tools

```sh
/usr/bin/python3 -m pip install pyftpdlib numpy pillow   # core
/usr/bin/python3 -m pip install pygame sounddevice       # boxclient only
```

Use `/usr/bin/python3` (Apple 3.9.6). Homebrew Python 3.14 has a broken
`pyexpat` linkage on some macOS versions.

---

## Remote Control Loop (`bridge/`)

An agent loop that lets a Mac script drive DOS commands over Wi-Fi without
any serial connection:

1. Mac writes a batch file (`CMD.BAT`) to the FTP share.
2. The on-DOS `AGENT.BAT` loop polls for it via `FTP.EXE`, runs it with output
   redirected to `OUT.TXT`, and uploads the result.
3. Mac reads `OUT.TXT` for the output.

This was how we deployed and iterated the `CALIB.EXE` calibration probe on the
real hardware — driving undocumented hardware registers over the network with
no attached debugger.

```sh
/usr/bin/python3 bridge/compaq_ctl.py --host 172.20.10.x
```

---

## Hard-won Hardware Gotchas

**Build DOS clients for the 286 (`-2`), not 386 (`-3`)**  
`-3` emits 386-only opcodes. On a 286 they trigger invalid-instruction traps
that freeze the machine silently — no error message. DOSBox is 386+ so emulator
tests never catch this. All `virtvga/dos/build*.sh` use `-ml -2`.

**TCP video freezes the 286 in ~53 seconds**  
A TCP video stream to the 286 deadlocks when the receiver's window fills:
`asio::write` blocks on the host, the 286 never sends a window-update ACK
(nothing to piggyback it on), and the TCP persist timer backs off to seconds.
The result is exactly one connection worth of frames then a 53-second hang.
Fix: video on **UDP** (no window, no retransmit, drop-and-continue). Audio and
keys stay on TCP (small, reliable).

**mTCP UDP callback MUST call `Buffer_free(packet)`**  
`Udp::registerCallback` hands the packet buffer to your handler and the handler
owns it. Not freeing it silently exhausts the pool (16 packets) and reception
stops. The symptom is exactly `PACKET_BUFFERS` (16) frames received then nothing.

**`-dCPQ` vs default build**  
The default `BOXALL`/`BOXVIEW` uploads the box font via VGA plane-2 / `INT 10h`.
On the Compaq (no VGA) it must use port `23C6h` bit 3. Always deploy the
`-dCPQ` build to the real hardware. The two builds are not interchangeable.

**UNISOUND, not CTCM, for AWE32 on a 286**  
Creative's `CTCM` PnP configurator requires a 386. On the Portable III it does
nothing (the CPU check fails silently). Use [UNISOUND.COM](https://github.com/JazeFox/Unisound)
(JazeFox), which is 8086/286-compatible.

**`nosound=false` + `SDL_AUDIODRIVER=dummy` for correct audio timing**  
With `nosound=true`, the DOSBox mixer is clocked off emulated events and
produces ~84% of real-time samples. The fix is `nosound=false` plus launching
with `SDL_AUDIODRIVER=dummy` so the OS-level dummy device clocks the mixer at
real-time without playing audio through the Mac's speakers.

**PicoMEM + internal hard drive**  
The PicoMEM coexists with a real internal drive IF its RAM/EMS emulation is
disabled. With RAM emulation on, accessing the real drive can conflict with the
PSRAM — disable RAM emulation first. MFM/XT (DMA) controllers are excluded;
IDE/AT drives (like the Conner CP-3024) should work after disabling RAM emulation.

**Partition type must be `0x06`**  
DOS 6.22 predates LBA and doesn't recognize `0x0E` (FAT16-LBA). Use `0x06`.

**PicoMEM ROM address**  
Default `D000`. If the "Press S" prompt never appears, try `C800`. Avoid `E000`
(conflicts with Compaq's own option ROMs; the Compaq BIOS only scans `C000`–`DF80`).

**dosbox-x requires `cputype=auto`**  
Strict `cputype=286` throws an invalid-opcode flood booting MS-DOS. Use `cputype=auto`.

**UDP frame rate sweet spot: 20 fps**  
At 30 fps the NE2000 receive ring overruns and delivered frames *fall* (839→508
fragments). At 20 fps the ring stays clear and delivers ~13.6 fps to the screen.

**Plasma shading polarity: `0x07` = BRIGHT, `0x0F` = DIM**  
In 23C6h half-intensity mode the intensity bit (attr bit 3) **dims** — opposite
to normal CGA. Attribute `0x07` (bit 3 = 0) is full brightness; `0x0F` (bit 3 = 1)
is half. Confirmed on hardware with a real scene (Matrix white room + DOOM HUD).

---

## Sources

- PicoMEM: <https://github.com/FreddyVRetro/ISA-PicoMEM>
  · setup guide: <https://www.minuszerodegrees.net/PicoMEM/>
- mTCP: <http://brutmanlabs.org/mTCP/>
- Compaq Portable III video hardware (23C6h register): <https://www.seasip.info/VintagePC/compaq3.html>
- UNISOUND (AWE32 on 286): <https://github.com/JazeFox/Unisound>
- FastDoom: <https://github.com/viti95/FastDoom>

---

## License

All original source code in this repository is **MIT-licensed** — see [LICENSE](LICENSE).

This repository does **not** contain MS-DOS, Compaq firmware, or DOOM game data.
Those are proprietary; the build scripts expect you to supply them (or use FreeDOS,
which is fully GPL-licensed and free).

Bundled GPL components:
- PicoMEM drivers (GPL-2.0, FreddyVRetro) — `picomem/drivers/`
- mTCP tools (GPL-3.0, Michael Brutman) — `picomem/drivers/mtcp/` + `COPYING.TXT`
- FastDoom (GPL-2.0, viti95) — `virtvga/doom-wireframe/FastDoom/` (git submodule)
- Combined DOSBox+patch binary: GPL-2.0+ (never distributed — `build.sh` builds it locally)

See [NOTICE](NOTICE) for full details.
