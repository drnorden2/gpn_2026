"""Error-diffusion dithers. NOTE: these 'boil' on video (per-frame noise crawls);
prefer ordered/blue-noise for motion. Great for stills and high detail."""
import numpy as np

# kernel = list of (dx, dy, weight); weights sum to 1 (Atkinson intentionally < 1)
KERNELS = {
    "fs": [(1, 0, 7 / 16), (-1, 1, 3 / 16), (0, 1, 5 / 16), (1, 1, 1 / 16)],
    "atkinson": [(1, 0, 1 / 8), (2, 0, 1 / 8), (-1, 1, 1 / 8), (0, 1, 1 / 8),
                 (1, 1, 1 / 8), (0, 2, 1 / 8)],
    "jarvis": [(1, 0, 7 / 48), (2, 0, 5 / 48), (-2, 1, 3 / 48), (-1, 1, 5 / 48),
               (0, 1, 7 / 48), (1, 1, 5 / 48), (2, 1, 3 / 48), (-2, 2, 1 / 48),
               (-1, 2, 3 / 48), (0, 2, 5 / 48), (1, 2, 3 / 48), (2, 2, 1 / 48)],
    "stucki": [(1, 0, 8 / 42), (2, 0, 4 / 42), (-2, 1, 2 / 42), (-1, 1, 4 / 42),
               (0, 1, 8 / 42), (1, 1, 4 / 42), (2, 1, 2 / 42), (-2, 2, 1 / 42),
               (-1, 2, 2 / 42), (0, 2, 4 / 42), (1, 2, 2 / 42), (2, 2, 1 / 42)],
    "burkes": [(1, 0, 8 / 32), (2, 0, 4 / 32), (-2, 1, 2 / 32), (-1, 1, 4 / 32),
               (0, 1, 8 / 32), (1, 1, 4 / 32), (2, 1, 2 / 32)],
    "sierra": [(1, 0, 5 / 32), (2, 0, 3 / 32), (-2, 1, 2 / 32), (-1, 1, 4 / 32),
               (0, 1, 5 / 32), (1, 1, 4 / 32), (2, 1, 2 / 32), (-1, 2, 2 / 32),
               (0, 2, 3 / 32), (1, 2, 2 / 32)],
    "sierra_lite": [(1, 0, 2 / 4), (-1, 1, 1 / 4), (0, 1, 1 / 4)],
}


def diffuse(g, kernel="fs", serpentine=True):
    g = np.array(g, dtype=np.float64)
    H, W = g.shape
    out = np.zeros((H, W), dtype=np.uint8)
    k = KERNELS[kernel]
    for y in range(H):
        rng = range(W - 1, -1, -1) if (serpentine and y & 1) else range(W)
        flip = -1 if (serpentine and y & 1) else 1
        for x in rng:
            old = g[y, x]
            new = 1.0 if old >= 0.5 else 0.0
            out[y, x] = int(new)
            err = old - new
            for dx, dy, w in k:
                nx, ny = x + dx * flip, y + dy
                if 0 <= nx < W and 0 <= ny < H:
                    g[ny, nx] += err * w
    return out
