#!/usr/bin/env /usr/bin/python3
"""Render every dataset image through every variant -> bench/rendered/<variant>/<id>.png."""
import json
import shutil
from pathlib import Path

from PIL import Image

import variants

HERE = Path(__file__).resolve().parent
IMAGES = HERE / "images"
RENDERED = HERE / "rendered"


def main():
    labels = json.loads((HERE / "labels.json").read_text())["labels"]
    if RENDERED.exists():
        shutil.rmtree(RENDERED)
    for vname in variants.VARIANTS:
        (RENDERED / vname).mkdir(parents=True)

    ids = sorted(labels)
    for i, img_id in enumerate(ids):
        src = str(IMAGES / f"{img_id}.jpg")
        for vname, fn in variants.VARIANTS.items():
            arr = fn(src)
            Image.fromarray(arr).save(RENDERED / vname / f"{img_id}.png")
        if (i + 1) % 20 == 0:
            print(f"  rendered {i + 1}/{len(ids)} images x {len(variants.VARIANTS)} variants")
    print(f"done: {len(ids)} images x {len(variants.VARIANTS)} variants -> {RENDERED}")


if __name__ == "__main__":
    main()
