# Rendering-quality benchmark

An **automated, objective** way to compare box-pixel rendering strategies: render
labeled photos through each strategy, then ask a vision model whether it can still
recognize the subject. Higher recognizability = the rendering preserved more
information. Turns "which dither/shading looks better?" into a number.

Fully local (Ollama), no API key, free.

## Pipeline

```
fetch.py       100 labeled Imagenette images (10 ImageNet classes) -> images/ + labels.json
render_all.py  every image x every variant -> rendered/<variant>/<id>.png  (640x400 grayscale)
judge.py       local vision model scores each render (see Methodology) -> results.json
score.py       per-variant leaderboard -> leaderboard.json
run.py         all of the above in order
```

Run it:
```sh
/usr/bin/python3 run.py            # PER_CLASS env (default 5) sets images/class
/usr/bin/python3 score.py          # re-print the leaderboard anytime (works on partial results.json)
```

## Methodology — score against the model's reading of the *original*

The clever bit (and the reason the numbers are trustworthy): a render is **not**
scored against the ground-truth label. It's scored against **what the same model
sees in the full-quality original**:

1. Describe the **ORIGINAL** photo → the model's own reading (the reference).
2. Describe the **RENDER**.
3. The model judges the match → **MATCH +1 · MISS −1 · ERROR −2**.

Why this is better than ground-truth accuracy: it **controls for the model's own
perception**. If the model misreads an ambiguous original (a tench as "ovoid
creatures") *and* misreads the render the same way, that's a MATCH — correct,
because the *rendering* preserved what was perceivable. Ground-truth scoring would
wrongly punish the render for the model's limitation. (Measured original-recognition
rate here: **83%** — a solid reference; the relative scoring absorbs the other 17%.)

### Why describe-then-ask (two model calls)
Forcing the small model to emit a category via a **JSON enum collapsed it to a
default** ("English springer (dog)" for everything) even though its *open-ended*
descriptions were spot-on. So recognition is two steps: (1) the model **describes**
freely (what it's good at), (2) the model **classifies/compares** that description.
No grammar-constrained decoding on the vision step.

## Variants under test (`variants.py`)

| variant | what it is |
|---|---|
| `fs_1bit` | Floyd–Steinberg 1-bit |
| `ordered_1bit` | Bayer 8×8 ordered 1-bit |
| `shade2` | per-cell adaptive 2-level (block-truncation), **perceptual** luma — black/full |
| `shade3` | per-cell adaptive 3-level — **black / middle / full** = the HARDWARE CEILING |
| `shade3_linear` | shade3 but quantized in **linear** light — isolates the gamma fix |
| `roto` | edge-protected washout / rotoscope (line-art, 1-bit) — the sparse-transfer mode (~23% cell churn/frame vs ~41% baseline). Tests whether that bandwidth win costs recognizability. Drives the real `convert` pipeline. |
| `objdither` | object-dither refinement of roto (adaptive: dither tone, snap flats) |

> **3-shade hardware ceiling.** The plasma shaded mode realizes only **3** intensities
> (black / middle / full); a 4th needs the attribute bit that makes the cell **blink**
> → useless. So `shade4`/`shade8` (which modelled 4/8 unachievable levels) were
> **removed** — `shade3` is the real maximum. (`edge_calm` likewise excluded — its
> churn ≈ baseline.) The edge mode lives in `demo/convert/` (`roto`/`objdither`).

All render to 640×400 grayscale (neutral for recognition; amber is display-only).

## Findings (3-shade ceiling, 7 variants, 30 images/variant)

| variant | score/img | MATCH |
|---|---:|---:|
| `shade2` | −0.80 | 3/30 |
| `ordered_1bit` / `fs_1bit` | −0.87 | 2/30 |
| `shade3_linear` / `roto` | −0.90 | 2/30 |
| `shade3` | −0.97 | 1/30 |
| `objdither` | −1.03 | 0/30 |

**The "more levels win" gradient lived ABOVE the hardware ceiling.** The earlier
8-variant pass was cleanly monotonic (`shade8` −0.60 > `shade4` −0.67 > `shade2`
−0.80 > 1-bit −0.87). But 4/8 levels are unachievable. Recast to the **3 shades the
display can actually produce**, that gradient **collapses**: `shade3` does *not* beat
`shade2` (it scored below it, and below plain 1-bit), and `shade3_linear` ≈ `shade3`
(the perceptual-beats-linear effect didn't replicate either). **Practical takeaway:
at 3 shades, shading buys no clear recognizability win over 1-bit dithering** — the
advantage was entirely in levels the hardware can't show.

> **⚠️ This whole band is within noise.** These are 0–3 MATCHes out of 30; `shade3`
> landing *below* `shade2` is almost certainly an n=30 swing (the 4/8-level results
> prove 3 levels shouldn't be *worse* than 2). At n=30 the seven variants are a
> **statistical dead-heat clustered near the floor** (−0.80…−1.03). Trust the
> *cluster* ("no clear winner at 3 shades"), not the order within it. To actually
> separate them, run `PER_CLASS=10` (all 100 images) — but the gaps may stay inside
> the noise. The full-res side-by-side is `compare.py` (on the Mac).

- Near-0 ERRORs — the model always recognizes *something*; renders change *what* it
  sees, not whether it sees anything.
- Absolute scores are low because the bar is the model's *exact* original reading;
  the **gaps** are the signal — and here, at 3 shades, there barely are any.

## How to extend

- **Add a rendering strategy** — drop a `name -> fn(src_path) -> (640,400) uint8`
  entry into `variants.py:VARIANTS`, then `render_all.py` + `judge.py`. Natural next
  candidates: **blue-noise level dithering**, more/fewer levels, an amber palette,
  a non-uniform (perceptual) level spacing, error-diffused *levels*.
- **Scale up** — `PER_CLASS=10 /usr/bin/python3 run.py` → all 100 images for tighter
  numbers (judge is the slow part: ~14 s/vision call on `gemma4:e4b`).
- **Swap the judge** — `MODEL=<ollama-model> ...` for any local vision model; or wire
  the Claude API in `judge.py` (`anthropic` Batch API) for a stronger/faster judge.
- **More classes / a different dataset** — edit `fetch.py:CLASSES` (more classes =
  a harder, more discriminating recognition task).
- **Add metrics** — a ground-truth-accuracy column, per-class breakdown, or a
  confidence score, alongside the relative MATCH/MISS/ERROR.
- **New questions the same harness answers** — resolution (box size), aspect
  correction, temporal stability for video (does the dither "boil" frame-to-frame?),
  amber vs grayscale legibility.

## Full-res comparison viewer — on the Mac (`compare.py`)

To actually *judge* rendering quality you need to see the detail, so this is a
**Mac** viewer at native resolution — **not** a DOS movie (the 160×100 box page is
far too coarse for a 9-up comparison; the player can't show it meaningfully). Per
image it shows the **original photo** + all 8 styles, each at the style's native
640×400:

```
original       fs_1bit       ordered_1bit
shade2         shade4        shade8
shade4_linear  roto          objdither
```

```sh
/usr/bin/python3 compare.py            # interactive: 1 representative image/class
/usr/bin/python3 compare.py all        # step through all 100 images
```
- **← / →** previous / next image · **1–9** zoom a panel to the whole window (full
  res) · **0 / G** back to grid · **ESC / Q** quit.
- Headless capture for sharing/CI: `compare.py --shot <idx> <out.png>` renders one
  image's full-res grid to a PNG (no window). Needs **pygame** + the bench
  `variants` + `images/`.

## Files / artifacts
`fetch.py · variants.py · render_all.py · judge.py · score.py · run.py · compare.py`
— code. `images/ · rendered/ · cache/` — data (gitignored). `labels.json ·
orig_desc.json · results.json · leaderboard.json` — run state. Needs `numpy`,
`pillow`, `ollama` (run with `/usr/bin/python3`) and an Ollama server with a vision
model (`gemma4:e4b`). `compare.py` additionally needs **pygame**.
