# Compaq SETUP / INSPECT / DIAGNOSTICS 8.00 DP256

The genuine Compaq **Computer Setup / Diagnostics** for ISA machines, version 8.00
DP256 — `README.TXT` lists **COMPAQ PORTABLE III** explicitly. This is the tool that
configures the Portable III's CMOS (it has no ROM setup), including the **fixed-disk
type** — i.e. setting *Fixed Disk = None* to stop the internal Conner drive fighting
the PicoMEM for INT 13h.

> **Provenance:** rescued on 2026-06-06 from `/private/tmp` (yesterday's image build),
> which is wiped on reboot. Consolidated here so it isn't lost.
>
> **Rights:** proprietary Compaq/HP firmware tooling — *user‑supplied* for your own
> Portable III, not redistributed (matches the rights policy in `../requirements.txt`).
> This is not a git repo; if it ever becomes one, git‑ignore this folder.

## `tools/` — the extracted utilities
| File | What it does |
|---|---|
| `SETUP.EXE` | **Computer Setup** — initializes system config memory (CMOS): date, memory, **fixed-disk type** |
| `INSPECT.EXE` | reports current config: startup files, memory map, ROM versions |
| `DIAG.EXE` + `DIAG.OVL` + `DIAG.CPQ` | hardware diagnostics |
| `TEST.COM` | component test (older ISA machines, 256 KB+, 3.5" A:) |
| `ARSTART.COM`, `MDMI.EXE` | autorun / module loader |
| `README.CPQ`, `README.TXT` | original Compaq notes (menu + supported-machine list) |

## `images/` — the disk-image variants we built from those files
| Image | Size | Notes |
|---|---|---|
| `diag360_A.img` / `diag360_B.img` | 360 KB ×2 | the **split** version (fits a 360 KB drive A:) |
| `diag720.img` | 720 KB | single 720 KB diag disk |
| `CPQSETUP.img` | 720 KB | SETUP-focused build |
| `CPQSET12.img` | 1.2 MB | full SETUP+DIAG (referenced by the main README) |
| `CPQBOOT12.img` | 1.2 MB | **bootable** 1.2 MB variant |

## Using it on the Compaq
`SETUP.EXE` is a **full-screen interactive** program. Two standing caveats from this
session before relying on it to "remove the internal disk":
1. The agentic control loop can't safely drive a continuously-running full-screen
   program yet (needs the TSR mode) — so for now this is run **by hand** on the Compaq.
2. The Portable III's **CMOS battery is dead**, so a `Fixed Disk = None` change won't
   survive a power-off. Physically disconnecting the Conner drive is the durable fix.
