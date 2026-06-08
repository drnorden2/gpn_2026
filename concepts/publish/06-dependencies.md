# Dependency & artifact manifest

The authoritative list of everything the project depends on, with license and a
**rights note** for each. The pip-installable subset lives in the root
`requirements.txt` (this doc is the full picture and the rationale).

**Governing rule:** we never ship, mirror, or link-for-download any software that
requires a license the user must hold. Proprietary artifacts are *user-supplied*;
the default build uses free substitutes so nothing proprietary is required.

---

## How the actual dependencies were determined

- **Python:** scanned every `*.py` for non-stdlib imports (excluding the vendored
  dosbox build tree). Real third-party deps = **`pyftpdlib`, `numpy`, `pillow`**.
  (`markdown2`/`requests` appeared only inside `virtvga/build/`'s vendored upstream,
  not in project code — excluded.)
- **System/CLI:** scanned `*.py`/`*.sh` for invoked tools. Real ones:
  `mtools` (mcopy/mdir/mformat/mpartition), `dosbox-x`, `dosbox-staging`, `nasm`,
  ImageMagick (`convert`/`magick`), `docker`, `dd`, `diskutil`, plus the dosbox build
  chain (`cmake`/`ninja`/`meson`/`vcpkg`) and Open Watcom (via Docker).

---

## 1. Python packages — pip-installable (the only active `requirements.txt` lines)

| Package | License | Used by |
|---|---|---|
| `pyftpdlib` | MIT | `ftp_server.py`, control-loop transport |
| `numpy` | BSD-3-Clause | downsampler dither/resample math |
| `pillow` | MIT-CMU (HPND) | image I/O, contact sheets, MP4-frame previews |

All permissive → safe to depend on and document. Install with Apple's
`/usr/bin/python3` (Homebrew 3.14 is broken on this Mac).

## 2. System tools — package-manager installed (not pip, not committed)

| Tool | License | Role |
|---|---|---|
| `mtools` | GPL-3.0 | build/edit the FAT16 image |
| `dosbox-x` | GPL-2.0+ | boot/verify DOS images (`cputype=auto`) |
| `dosbox-staging` | GPL-2.0+ | base emulator; patched into the gfx-card sender |
| `nasm` | BSD-2-Clause | assemble `render.asm` |
| ImageMagick | ImageMagick License | previews/contact sheets |
| Docker | Apache-2.0 | runs the Open Watcom container |
| `dd`, `diskutil` | OS built-in | raw image / SD-card mount |

## 3. Build toolchains — fetched on demand, never committed

| Toolchain | License | Note |
|---|---|---|
| Open Watcom (Docker `mmastrac/openwatcom:2021-06-01`) | Sybase OW Public License 1.0 | ⚠️ runtime-exception ambiguity → **ship C source, not Watcom-built `.EXE`s** |
| cmake / ninja / meson / vcpkg | BSD/Apache/MIT | drive `virtual-gfx-card/build.sh` |

## 4. Fetched-at-build, freely redistributable artifacts

| Artifact | License | Source | Note |
|---|---|---|---|
| **FreeDOS** | GPL | freedos.org | **Default OS** — makes the build self-contained & legal |
| PicoMEM drivers | GPL-2.0 | FreddyVRetro/ISA-PicoMEM | fetched with its license; not committed |
| mTCP (open tools) | GPL-3.0 | brutman.com/mTCP | fetch official archive; exclude closed `netdrive.*`/`httpserv.exe` |

## 5. USER-SUPPLIED proprietary artifacts — you must own the rights

**None of these are provided, mirrored, or linked-for-download by this project.**

| Artifact | Owner | Status |
|---|---|---|
| **MS-DOS 6.22** (system + utils) | Microsoft | Proprietary. Optional alt to FreeDOS; supply your own licensed copy in a git-ignored `dos-supplied/`. |
| **Full/registered DOOM** (`doom.wad`, `doom2.wad`) | id Software | Proprietary. You must own it. Not provided. |
| **DOOM shareware** (`doom1.wad`) | id Software | Distributable only under id's shareware license, for the demo. Obtain from a legitimate shareware source; we commit/mirror no WAD. |
| **Compaq/HP SETUP/INSPECT/DIAG** | HP (ex-Compaq) | Proprietary firmware tools. User-obtained only. |

## 6. Optional external tools — only on content you're allowed to use

| Tool | License | Rights caveat |
|---|---|---|
| `yt-dlp` | The Unlicense (tool is free) | **Downloading YouTube content may breach YouTube's ToS** unless you have rights (your own uploads, Creative Commons, or explicit permission). Use only on content you may download. Kept OUT of the active `requirements.txt` list so the file never implies "go download videos"; install separately with `pip install yt-dlp`. |
| `ffmpeg` | LGPL/GPL (build-dependent) | preview/transcode helper |

---

## Cross-reference: the "no binaries in git" rule

Every artifact in §3–§6 is **fetched or built locally, never committed** — which
also satisfies the rule that *no binary files enter the repo* (see
`04-redistribution-and-gitignore.md`). The repo holds **source, scripts, and docs
only**; binaries are produced or downloaded on the user's machine.
