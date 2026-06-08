# Publishing plan — Compaq Portable III + PicoMEM

This folder is the **planning workspace** for taking this project public on GitHub.
Nothing here changes the repo yet — it captures the research, decisions, and the
target structure so we (and parallel agents) agree on the plan before moving files.

> Status: **planning / pre-execution.** None of the restructuring or file removals
> described here have been applied to the live tree yet.

> **Decisions locked (2026-06-06):**
> 1. **DOS strategy → FreeDOS default**, MS-DOS 6.22 optional user-supplied drop-in.
> 2. **GPL drivers/tools → fetched via script** at build time (not committed).
> 3. **Execution → deferred.** Keep this as a reviewable plan; the live tree stays
>    untouched until explicitly told to execute.
> 4. **No binaries in git → blanket rule.** Repo holds source/scripts/docs only;
>    all executables, objects, disk images, and compiled/preview media (incl.
>    screenshots) are excluded by extension and built/fetched locally.

## The two asks (from the brief)

1. **A licensing model with zero legal stress.** Our own code is MIT. Everything
   third-party stays under whatever license it already has — and crucially, the
   proprietary stuff (MS-DOS 6.22, Compaq disks, DOOM data) is **not redistributed**
   at all; we link to it and let the user supply it. → `01-licensing-model.md`
2. **A project structure that makes the deliverables legible.** This repo is really
   *five* reusable things wearing one trench coat; the structure should say so.
   → `02-deliverables.md` and `03-repo-structure.md`

## Documents in this folder

| File | What it covers |
|---|---|
| `01-licensing-model.md` | The licensing model: MIT for ours, per-component status of everything bundled, the "no liability" rationale, recommended LICENSE + NOTICE files |
| `02-deliverables.md` | The five deliverables this project actually ships, in plain terms, mapped to current paths |
| `03-repo-structure.md` | Proposed public repo layout that surfaces those five deliverables, with a migration map from today's tree |
| `04-redistribution-and-gitignore.md` | The concrete keep/exclude list, `.gitignore`, and how a user assembles a working system from legal parts (FreeDOS default) |
| `05-learnings.md` | The hard-won engineering learnings worth foregrounding for readers (the "why this was hard" highlights) |
| `06-dependencies.md` | Full artifact/dependency manifest with per-item license + rights notes; backs the root `requirements.txt` |

## One-paragraph executive summary

The project bundles a lot that we **didn't** write and **can't** legally republish —
MS-DOS 6.22 binaries (and the 504 MB `hd504.img` that embeds them), a 722 MB
DOSBox build tree containing a compiled GPL binary, DOOM WADs, and a couple of
closed-source mTCP tools. The plan: **MIT-license our own code, ship build/fetch
scripts instead of artifacts, default the build to FreeDOS** (fully redistributable)
with MS-DOS 6.22 as an optional user-supplied drop-in, **keep the GPL drivers with
their notices + source links**, and **git-ignore everything proprietary or
rebuildable**. The result is a self-contained, legally clean repo that still
reproduces the whole system — and it reframes the work as five reusable
deliverables instead of one bespoke disk image.
