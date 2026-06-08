# Licensing model — "MIT for ours, hands-off everything else"

**Goal stated by the owner:** publish with no legal stress / no liability. Our own
work is MIT. Whatever third-party material is used keeps its own license. If some
of it is effectively GPL, that's fine for this project. The one hard rule we add:
**we do not redistribute anything proprietary** — we link to it and the user
supplies it themselves.

> Not legal advice. This is a risk-minimizing plan by a non-lawyer. For the
> proprietary items the conservative call (don't redistribute) is the only
> low-risk option regardless of how tolerated "abandonware" copies are in practice.

---

## The model in three sentences

1. **Everything we wrote → MIT** (a single `LICENSE` at the repo root, plus a short
   per-file SPDX header where practical).
2. **GPL components we lean on (PicoMEM drivers, mTCP open tools, the DOSBox patch)
   → keep their license, ship the license text, link to upstream source.** Our patch
   to DOSBox is a GPL-2.0+ derivative when combined — that's acceptable and expected.
3. **Proprietary components (MS-DOS 6.22, Compaq SETUP/diag, DOOM WADs, closed mTCP
   tools) → never committed.** The repo ships scripts + instructions to fetch/supply
   them; the default build path uses fully-free substitutes so the repo works with
   zero proprietary downloads.

This keeps the liability surface to essentially zero: we only redistribute things
we're licensed to redistribute (our MIT code + GPL code with notices), and we make
the project *buildable* without ever hosting a copyrighted byte.

---

## Per-component status (researched 2026-06-06, sourced)

### ✅ Safe — we redistribute these

| Component | License | Action |
|---|---|---|
| **Our code** — player (`player40.c`, `textplayer.c`, `player.c`), encoders, `convert/` framework, `bridge/`, `virtvga/boxstream`, build/patch scripts, `ftp_server.py` | **MIT (ours)** | `LICENSE` (MIT) + SPDX headers |
| **PicoMEM DOS drivers** — `PM2000.COM`, `PMINIT`, `PMEMM`, `PMMOUSE`, `PMDFS3`, `PICOMEM`, `NE2000.COM`, `ASTCLOCK` (from [FreddyVRetro/ISA-PicoMEM](https://github.com/FreddyVRetro/ISA-PicoMEM)) | **GPL-2.0** | Bundle WITH NOTICE: include GPL-2.0 text + link to upstream source. *(Cleaner alternative: fetch via script instead of committing.)* |
| **mTCP open tools** — `DHCP`, `PING`, `FTP`, `FTPSRV`, `HTGET`, `IRCJR`, `NC`, `TELNET`, `SNTP`, etc. (Michael Brutman) | **GPL-3.0** | Bundle WITH NOTICE: ship `COPYING.TXT` (already present) + link the matching mTCP **source** archive (brutman.com/mTCP). *(Cleaner: fetch the official zip via script.)* |
| **dosbox-staging patch** — our `virtvga/integration.patch` + `boxstream/` module | dosbox-staging is **GPL-2.0-or-later**; combined work is GPL-2.0+ | Ship the **patch + build script + our source** only. MIT source is GPL-compatible; add a header noting the *combined* binary is GPL-2.0+. |

### 🚫 Never commit — link / user-supplied instead

| Component | Why | Action |
|---|---|---|
| **MS-DOS 6.22** — `IO.SYS`, `MSDOS.SYS`, `COMMAND.COM`, all `picomem/dos/*` utilities, `picomem/src/MSDOS622-boot.img` | Microsoft, fully proprietary. MS open-sourced only DOS 1.25 / 2.0 / 4.00 — **not 6.22**. Tolerated ≠ licensed. | **Do not bundle.** Default build to **FreeDOS** (GPL, redistributable); document MS-DOS 6.22 as optional user-supplied. |
| **`picomem/images/hd504.img`** (504 MB) | It *embeds* MS-DOS 6.22, so it's as infringing as the binaries — plus it's huge. | **Do not bundle.** Rebuild it from a script using user-supplied/FreeDOS + our files. |
| **Compaq Portable III SETUP / INSPECT / DIAG / diag disk images** | Compaq → HP proprietary firmware utilities; no public redistribution grant found. | **Do not bundle.** Link archive.org / PCjs / HP. *(None currently committed — keep it that way.)* |
| **mTCP `netdrive.exe`, `netdrive.sys`, `httpserv.exe`** | These specific tools are **closed-source** (not under mTCP's GPLv3). | **Remove / do not bundle.** They're not needed for our pipeline. |
| **DOOM WADs** — `doom1.wad`, `MODE*.WAD`, `FONTH.WAD`, etc. | `doom1.wad` is id Software proprietary shareware data; not freely redistributable. | **Do not bundle.** Script fetches shareware WAD from a documented source; never commit. |
| **`virtvga/build/` tree (722 MB)** | Contains a full dosbox-staging git clone (`.git`), a **compiled GPL `dosbox` binary** (whose exact corresponding source we'd have to publish), vendored vcpkg libs (mixed licenses), and build objects. | **Git-ignore entirely.** `build.sh` already reproduces it from scratch. |
| **FastDoom** (`virtvga/doom-wireframe/FastDoom/`, its own `.git`) | GPL-2.0 source with its own upstream; nested git repo. | **Don't vendor.** Link upstream + a Dockerfile/script to build it. Never ship WADs. |

### ➖ Not bundled anyway (tools / deps) — just declare them

| Component | License | Note |
|---|---|---|
| **Open Watcom** (DOS C compiler, via Docker) | Sybase Open Watcom Public License 1.0 | Not bundled (pulled in Docker). ⚠️ **Uncertain:** its runtime lib links into output `.exe`s and the license lacks a clear runtime exception — so prefer **shipping C source + build script** over shipping the compiled DOS `.exe`s. Flagged, not guessed. |
| **yt-dlp** | The Unlicense (public domain) | External tool, not bundled. Just listed as a dependency. |
| **pyftpdlib / numpy / pillow** | MIT / BSD-3-Clause / MIT-CMU(HPND) | All permissive; declared in `requirements.txt`, not bundled. |

---

## Files to add at the repo root

- **`LICENSE`** — MIT, copyright the owner. Covers *our* code only.
- **`NOTICE`** (or `THIRD-PARTY-NOTICES.md`) — lists every third-party component we
  ship (PicoMEM drivers, mTCP tools, DOSBox patch base), its license, its license-text
  location in-tree, and a source URL. This is what satisfies the GPL-2.0/GPL-3.0
  "keep the notice + offer source" obligations.
- **A short "Licensing" section in the root `README.md`** that says, in plain English:
  *"All original code here is MIT. This repo does not contain MS-DOS, Compaq
  firmware, or DOOM game data — those are proprietary; the build scripts fetch or
  expect you to supply them, and the default build uses FreeDOS so nothing
  proprietary is required. Bundled GPL components (PicoMEM drivers, mTCP, the DOSBox
  patch) retain their licenses; see NOTICE."*

## Why this gives "no stress"

- We never host a copyrighted file we don't have rights to → **no DMCA exposure**,
  no "infringing but unenforced" gray zone in our repo.
- GPL components are honored exactly as GPL wants (notice + source link) → **no
  GPL-violation risk** from shipping driver binaries.
- The combined DOSBox binary is never shipped, only the patch → **no obligation to
  publish a full DOSBox corresponding-source bundle**.
- Output DOS `.exe`s built by Open Watcom (the one genuinely ambiguous item) are
  rebuilt from our source by the user → **the ambiguity never attaches to a file we
  distribute**.
- The default build uses FreeDOS → the project is **fully functional with 100%
  redistributable parts**; MS-DOS 6.22 becomes a personal, local choice the user
  makes on their own machine.
