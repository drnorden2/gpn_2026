#!/usr/bin/env /usr/bin/python3
"""Local-model quality judge (Ollama / gemma4:e4b).

Methodology (per the spec): for each image, the model describes the ORIGINAL and
the DOWNSAMPLED render, then the model is asked whether the two recognitions match.
  MATCH = +1   (render preserved the recognizable subject)
  MISS  = -1   (render shows a different subject than the original)
  ERROR = -2   (render is too degraded to identify anything)

This scores how well each rendering strategy PRESERVES what the model sees in the
original — controlling for the model's own perception. No API key (fully local).

  PER_CLASS env limits images per class (default 5 -> 50 images). MODEL overrides.
"""
import json
import os
import time
from pathlib import Path

import ollama

HERE = Path(__file__).resolve().parent
IMAGES = HERE / "images"
RENDERED = HERE / "rendered"
MODEL = os.environ.get("MODEL", "gemma4:e4b")
PER_CLASS = int(os.environ.get("PER_CLASS", "5"))

DESC = ("Describe the main object or scene in this low-resolution monochrome image in one or two "
        "sentences. Focus on the overall shape and name the single most likely real-world object.")


def describe(img):
    r = ollama.chat(model=MODEL, options={"temperature": 0},
                    messages=[{"role": "user", "content": DESC, "images": [str(img)]}])
    return r["message"]["content"].strip()


def match_score(orig, rend):
    p = (f'Description of an ORIGINAL photo:\n"{orig}"\n\n'
         f'Description of a heavily DOWNSAMPLED, degraded version of the SAME photo:\n"{rend}"\n\n'
         f'Does the degraded version show the SAME main object or scene as the original?\n'
         f'Reply with ONE word only:\n'
         f'MATCH = same main object/scene\nMISS = a different object/scene\n'
         f'ERROR = the degraded description is too vague to identify any object')
    try:
        r = ollama.chat(model=MODEL, options={"temperature": 0},
                        messages=[{"role": "user", "content": p}])
        o = r["message"]["content"].strip().upper()
    except Exception:
        return "ERROR", -2
    if "MATCH" in o:
        return "MATCH", 1
    if "MISS" in o:
        return "MISS", -1
    return "ERROR", -2


def pick_subset():
    labels = json.loads((HERE / "labels.json").read_text())["labels"]
    by_class = {}
    for img_id, lbl in sorted(labels.items()):
        by_class.setdefault(lbl, []).append(img_id)
    subset = []
    for lbl, ids in by_class.items():
        subset += ids[:PER_CLASS]
    return subset


def main():
    subset = pick_subset()
    variants = sorted(p.name for p in RENDERED.iterdir() if p.is_dir())
    print(f"judging {len(subset)} images x {len(variants)} variants with {MODEL}")

    # describe originals once (cached)
    cache = HERE / "orig_desc.json"
    orig = json.loads(cache.read_text()) if cache.exists() else {}
    for i, img_id in enumerate(subset):
        if img_id not in orig:
            orig[img_id] = describe(IMAGES / f"{img_id}.jpg")
            cache.write_text(json.dumps(orig, indent=2))
        print(f"  orig {i+1}/{len(subset)}", end="\r")
    print()

    results = {}
    t0 = time.time()
    for v in variants:
        rows = []
        for img_id in subset:
            try:
                rd = describe(RENDERED / v / f"{img_id}.png")
                verdict, score = match_score(orig[img_id], rd)
            except Exception:
                verdict, score = "ERROR", -2
            rows.append({"id": img_id, "verdict": verdict, "score": score})
        results[v] = rows
        done = sum(len(r) for r in results.values())
        print(f"  {v:<14} done  ({done} renders, {(time.time()-t0)/60:.0f} min elapsed)")
        (HERE / "results.json").write_text(json.dumps(results, indent=2))

    print(f"wrote results.json  ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
