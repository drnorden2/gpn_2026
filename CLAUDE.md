# Working agreement — Compaq Portable III + PicoMEM

**We run 4–10 agents in parallel on this project. `README.md` is our shared memory.**
It is the single source of truth for what works, what doesn't, and the hard-won gotchas.

## Before starting ANY task
- **Read `README.md` first** — every time. A peer agent may have updated it since you last
  looked (new gotcha, a deadend already tried, a path/decision that changes your approach).
- Check the **Status** section (what's done / in-flight) and **Gotchas** before touching
  hardware, the SD card, or the disk images — most traps are already documented there.

## After ANY relevant progress
Update `README.md` **immediately** — don't wait until the end of the task. "Relevant" =
anything that now works, anything that will ultimately shape what works, and (just as
important) **deadends/failures** so no one repeats them. Put it where it belongs:
- something now works / a new artifact → **Status** + the relevant section
- a trap, surprise, or root cause → **Hard-won gotchas**
- a reproducible procedure → the build/update/deploy sections
Be accurate: don't mark something ✅ unless it's verified (we read-back-verify card writes,
boot-verify images in dosbox-x, etc.). Aspirational ≠ done — use ⏳.

## Editing `README.md` with many agents live
- Make **small, targeted edits**; prefer **appending to lists** over rewriting sections.
- **Re-read the file right before editing** to avoid clobbering a peer's change.
- Keep entries terse and factual (one insight per bullet) so the file stays scannable.

## Project quick-facts (details in README.md)
- Target: Compaq Portable III (286) + PicoMEM ISA card; no working floppy.
- Deliverable: `picomem/images/hd504.img` — bootable MS-DOS 6.22 + `\DOS` + `\NET` + demo.
- Tools on the Mac: `mtools`, `dosbox-x` (use `cputype=auto`), `dosbox-staging`, Docker (Open Watcom).
- Card writes: `diskutil unmount` (NOT `eject`) + **always read-back-verify**.
