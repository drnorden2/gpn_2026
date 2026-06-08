# Proposed public repo structure

Goal: a layout where each of the five deliverables (`02-deliverables.md`) is its own
top-level, self-describing thing, and where nothing proprietary or rebuildable is
tracked. Names are a proposal — bikeshed freely.

---

## Target top-level layout

```
compaq-portable-picomem/
├── README.md                      # front door: what this is, the 5 deliverables, quickstarts, licensing blurb
├── LICENSE                        # MIT (our code)
├── NOTICE                         # third-party components, licenses, source links (GPL compliance)
├── CONTRIBUTING.md                # optional
├── .gitignore                     # excludes all proprietary + rebuildable artifacts (see doc 04)
│
├── docs/                          # the design/story docs, currently at root
│   ├── concept.md                 # ← CONCEPT.md
│   ├── video-hardware.md          # ← VIDEO.md (Portable III plasma, mode 40h, font-RAM)
│   ├── limits.md                  # ← LIMITS.md (performance ceilings)
│   └── gotchas.md                 # ← the "Hard-won gotchas" extracted from README
│
├── downsampler/                   # DELIVERABLE 1 — generic 1-bit converter
│   ├── README.md
│   ├── convert/                   # ← demo/convert/  (luma/tone/resample/dither/...)
│   ├── boxlib.py                  # ← demo/boxlib.py (the shared box-page format)
│   └── run_convert_test.py        # ← demo/run_convert_test.py (self-test + contact sheets)
│
├── agentic-bridge/                # DELIVERABLE 2 — remote/agentic DOS control
│   ├── README.md                  # ← bridge/README.md (expanded with the networking story)
│   ├── compaq_ctl.py  stage.py  protocol_test.py  screen.py  keys.py
│   ├── agent/                     # the on-DOS batch agent (AGENT.BAT, *.FTP)
│   └── ftp_server.py              # ← ftp_server.py (the Mac-side share)
│
├── compaq-revival/                # DELIVERABLE 3 — build the bootable image + card
│   ├── README.md                  # ← deploy/boot/update sections of root README
│   ├── build_image.sh             # NEW: assemble hd504.img from user-supplied/FreeDOS + our files
│   ├── card_layout.md             # ← SD card section
│   ├── files/                     # OUR config we may ship: CONFIG.SYS, AUTOEXEC.BAT, NET.BAT, MTCP.CFG
│   └── drivers/                   # GPL drivers WITH NOTICE  (or a fetch script — see doc 04)
│
├── video-pipeline/                # DELIVERABLE 4 — YouTube → box-pixel movie
│   ├── README.md
│   ├── fetch_youtube.sh           # NEW: sectioned yt-dlp helper
│   ├── encode_movie.py  encode.py # ← demo/encode_movie.py, demo/encode.py
│   └── run_movie.py               # ← demo/run_movie.py (encode → build → verify)
│
├── virtual-gfx-card/              # DELIVERABLE 5 — Mac sender + DOS client (boxstream)
│   ├── README.md                  # ← virtvga/README.md
│   ├── boxstream/                 # the dosbox module + tests + viewer (OUR code)
│   ├── integration.patch          # our GPL-2.0+ patch to dosbox-staging
│   ├── build.sh                   # clones + patches + builds dosbox from scratch
│   ├── dos-client/                # ← virtvga/dos/ (the NE2000/mTCP receiver source)
│   └── demo/                      # conf + run scripts; WAD fetched, NOT committed
│
└── players/                       # the on-target DOS players (OUR C code)
    ├── player40.c                 # mode-40h graphics path (runs on the Compaq)
    ├── textplayer.c               # reprogrammed-font fast path (~164 fps)
    ├── player.c                   # VGA/DOSBox-only reference
    └── render.asm  render.c       # renderers + the box LUT
```

> `players/` could also live inside `virtual-gfx-card/` since it's the receiving end
> of deliverable 5. Either is fine; keeping it separate makes the C artifacts easy to
> find. Decide during execution.

---

## Migration map (today → proposed)

| Today | Proposed | Notes |
|---|---|---|
| `demo/convert/`, `demo/boxlib.py`, `demo/run_convert_test.py` | `downsampler/` | clean move |
| `demo/encode*.py`, `demo/run_movie.py` | `video-pipeline/` | clean move |
| `demo/player*.c`, `demo/textplayer.c`, `demo/render.*` | `players/` | clean move |
| `demo/doom/`, `demo/source_frames/`, `demo/dosroot/`, `demo/build/` | **not tracked** | sample/build data; provide a small sample or a fetch script |
| `bridge/`, `ftp_server.py` | `agentic-bridge/` | clean move |
| `picomem/dos/`, `picomem/src/*.img`, `picomem/images/hd504.img` | **not tracked** | proprietary / rebuildable (doc 04) |
| `picomem/drivers/` (GPL parts) | `compaq-revival/drivers/` + NOTICE | drop `netdrive.*`, `httpserv.exe`; optionally fetch instead |
| `picomem/demo/` | drop | duplicate of players + a copied MOVIE.BIN |
| `virtvga/boxstream/`, `integration.patch`, `build.sh`, `dos/` | `virtual-gfx-card/` | clean move |
| `virtvga/build/` (722 MB) | **not tracked** | rebuildable by `build.sh` |
| `virtvga/doom-wireframe/FastDoom/` (nested `.git`) | drop / link upstream | don't vendor; Dockerfile + link |
| `virtvga/**/doom1.wad`, `*.WAD` | **not tracked** | proprietary game data; fetch script |
| `showcase/` (GIF renderer) | `showcase/` | already a clean standalone folder; reuses `downsampler`/`boxlib`. Output git-ignored. Good for the repo header image. |
| `CONCEPT.md`, `VIDEO.md`, `LIMITS.md` | `docs/` | move + cross-link |
| root `README.md` gotchas/deploy sections | split into `docs/gotchas.md` + per-deliverable READMEs | keep a tight root README that points outward |

---

## Open structure decisions (resolve before moving files)

- **Monorepo vs. submodules:** keep all five in one repo (recommended — they share
  `boxlib`/the box format and a single story) vs. splitting `downsampler` and
  `virtual-gfx-card` into standalone repos later if they get traction. *Recommend:
  one repo now, with clean folder boundaries so a future split is cheap.*
- **`boxlib.py` location:** it's the shared format used by both `downsampler` and
  `virtual-gfx-card`. Put it in `downsampler/` and import, or duplicate the spec.
  *Recommend: canonical in `downsampler/`, documented as the format spec.*
- **`players/` placement:** standalone vs. under `virtual-gfx-card/`. (see note above)
- **Ship driver binaries vs. fetch them:** GPL-legal either way; fetching keeps the
  repo smaller and dodges the "are these the exact GPL binaries + matching source"
  bookkeeping. *Recommend: fetch script; fall back to committing-with-NOTICE if a
  reliable upstream URL isn't stable.*
- **Old `demo/` and `picomem/` names:** the proposed names are more legible but break
  every path in the existing READMEs. Execution must update doc cross-references.
