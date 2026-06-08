#!/usr/bin/env /usr/bin/python3
"""Download a small labeled image set (fast.ai Imagenette, 10 ImageNet classes)
and sample N images per class into bench/images/, with bench/labels.json.

No auth needed. Run with /usr/bin/python3.
"""
import json
import random
import shutil
import tarfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache"
IMAGES = HERE / "images"
URL = "https://s3.amazonaws.com/fast-ai-imageclas/imagenette2-160.tgz"

# Imagenette WNID -> human label (the 10 classes)
CLASSES = {
    "n01440764": "tench (fish)",
    "n02102040": "English springer (dog)",
    "n02979186": "cassette player",
    "n03000684": "chain saw",
    "n03028079": "church",
    "n03394916": "French horn",
    "n03417042": "garbage truck",
    "n03425413": "gas pump",
    "n03445777": "golf ball",
    "n03888257": "parachute",
}
PER_CLASS = 10                      # 10 x 10 = 100 images


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    tgz = CACHE / "imagenette2-160.tgz"
    if not tgz.exists():
        print(f"downloading {URL} ...")
        urllib.request.urlretrieve(URL, tgz)
    root = CACHE / "imagenette2-160"
    if not root.exists():
        print("extracting ...")
        with tarfile.open(tgz) as t:
            t.extractall(CACHE)

    if IMAGES.exists():
        shutil.rmtree(IMAGES)
    IMAGES.mkdir(parents=True)

    rng = random.Random(42)
    labels = {}
    for wnid, name in CLASSES.items():
        src = root / "val" / wnid
        files = sorted(src.glob("*.JPEG"))
        pick = rng.sample(files, min(PER_CLASS, len(files)))
        for i, f in enumerate(pick):
            img_id = f"{wnid}_{i:02d}"
            shutil.copy(f, IMAGES / f"{img_id}.jpg")
            labels[img_id] = name

    (HERE / "labels.json").write_text(json.dumps(
        {"classes": list(CLASSES.values()), "labels": labels}, indent=2))
    print(f"wrote {len(labels)} images to {IMAGES} + labels.json "
          f"({len(CLASSES)} classes x {PER_CLASS})")


if __name__ == "__main__":
    main()
