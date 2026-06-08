#!/usr/bin/env /usr/bin/python3
"""Full-resolution rendering comparison viewer -- on the Mac, where the screen can
actually show the detail (the 160x100 box player can't, so this is NOT a DOS movie).

Per image: the ORIGINAL photo + all 8 benchmark styles, 3x3, each at the style's
native 640x400. Step through images and zoom any panel to inspect.

    original       fs_1bit       ordered_1bit
    shade2         shade4        shade8
    shade4_linear  roto          objdither

  /usr/bin/python3 compare.py [all]            interactive (default: 1 img/class)
      <- / ->   previous / next image
      1..9      zoom that panel to the whole window (full res);  0 / G  = back to grid
      ESC / Q   quit
  /usr/bin/python3 compare.py --shot IDX OUT.png   headless: save image IDX's grid

Needs pygame (the project already uses it) + the bench `variants` + `images/`.
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pygame

import variants as V

HERE = Path(__file__).resolve().parent
IMAGES = HERE / "images"
# Panel 0 is the original; the rest are whatever styles the bench defines (derived
# from VARIANTS so this never goes stale when variants are added/removed).
GRID = ["original"] + list(V.VARIANTS.keys())
NCOLS = 3
LABEL = (255, 190, 60)
BG = (16, 16, 16)


def select(arg):
    labels = json.loads((HERE / "labels.json").read_text())["labels"]
    by = {}
    for k, v in sorted(labels.items()):
        by.setdefault(v, []).append(k)
    return sorted(labels) if arg == "all" else [ids[0] for ids in by.values()]


def render_panels(img_id):
    """(label, RGB ndarray) for the original + 8 styles, at native resolution."""
    src = str(IMAGES / f"{img_id}.jpg")
    out = []
    for name in GRID:
        if name == "original":
            from PIL import Image
            rgb = np.asarray(Image.open(src).convert("RGB"))         # full source
        else:
            g = V.VARIANTS[name](src).astype(np.uint8)              # (400,640) gray
            rgb = np.repeat(g[:, :, None], 3, 2)
        out.append((name, rgb))
    return out


def to_surface(rgb):
    return pygame.surfarray.make_surface(np.transpose(rgb, (1, 0, 2)))


def blit_fit(screen, surf, rect, label, font):
    """Scale surf into rect preserving aspect, centered; draw its label."""
    rw, rh = rect[2], rect[3]
    sw, sh = surf.get_size()
    sc = min(rw / sw, rh / sh)
    w, h = int(sw * sc), int(sh * sc)
    sx = pygame.transform.smoothscale(surf, (w, h))
    x = rect[0] + (rw - w) // 2
    y = rect[1] + (rh - h) // 2
    screen.blit(sx, (x, y))
    if label:
        t = font.render(label, True, LABEL)
        screen.blit(t, (rect[0] + 4, rect[1] + 2))


def paint_grid(target, surfs, font, hdr):
    """Draw the 3x3 grid onto `target` (no flip -- works for the window or an
    offscreen Surface)."""
    target.fill(BG)
    W, H = target.get_size()
    nrows = -(-len(surfs) // NCOLS)                    # ceil division
    cw, ch = W // NCOLS, (H - 24) // nrows
    for i, (name, surf) in enumerate(surfs):
        r, c = divmod(i, NCOLS)
        blit_fit(target, surf, (c * cw, 24 + r * ch, cw, ch), name, font)
    target.blit(font.render(hdr, True, (120, 220, 255)), (6, 4))


def paint_zoom(target, name, surf, font, hdr):
    target.fill(BG)
    W, H = target.get_size()
    blit_fit(target, surf, (0, 24, W, H - 24), name, font)
    target.blit(font.render(hdr, True, (120, 220, 255)), (6, 4))


def shot(idx, outpath):
    """Headless: render image IDX's full-res grid to a PNG (verification/sharing)."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    surface = pygame.Surface((1680, 1050))
    font = pygame.font.SysFont("menlo,monaco,monospace", 22)
    ids = select("all")
    img_id = ids[idx]
    surfs = [(n, to_surface(rgb)) for n, rgb in render_panels(img_id)]
    paint_grid(surface, surfs, font, f"[{idx}] {img_id}")
    pygame.image.save(surface, outpath)
    print(f"wrote {outpath}  ({img_id})")


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--shot":
        shot(int(sys.argv[2]), sys.argv[3])
        return

    ids = select(sys.argv[1] if len(sys.argv) > 1 else "")
    pygame.init()
    screen = pygame.display.set_mode((1600, 1000), pygame.RESIZABLE)
    pygame.display.set_caption("bench: full-res style comparison")
    font = pygame.font.SysFont("menlo,monaco,monospace", 22)
    cache, i, zoom = {}, 0, None

    def surfs_for(idx):
        if idx not in cache:
            cache[idx] = [(n, to_surface(rgb))
                          for n, rgb in render_panels(ids[idx])]
        return cache[idx]

    running = True
    while running:
        hdr = f"[{i + 1}/{len(ids)}] {ids[i]}   (<- ->, 1-9 zoom, 0 grid, ESC)"
        surfs = surfs_for(i)
        if zoom is None:
            paint_grid(screen, surfs, font, hdr)
        else:
            paint_zoom(screen, surfs[zoom][0], surfs[zoom][1], font, hdr)
        pygame.display.flip()
        ev = pygame.event.wait()
        if ev.type == pygame.QUIT:
            running = False
        elif ev.type == pygame.VIDEORESIZE:
            screen = pygame.display.set_mode(ev.size, pygame.RESIZABLE)
        elif ev.type == pygame.KEYDOWN:
            k = ev.key
            if k in (pygame.K_ESCAPE, pygame.K_q):
                running = False
            elif k == pygame.K_RIGHT:
                i = (i + 1) % len(ids); zoom = None
            elif k == pygame.K_LEFT:
                i = (i - 1) % len(ids); zoom = None
            elif pygame.K_1 <= k <= pygame.K_9:
                zoom = k - pygame.K_1
            elif k in (pygame.K_0, pygame.K_g):
                zoom = None
    pygame.quit()


if __name__ == "__main__":
    main()
