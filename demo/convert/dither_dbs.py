"""Direct Binary Search: the quality ceiling. Iteratively minimizes HVS-perceived
squared error via toggle/swap. Expensive -> offline 'hero' mode only."""
import numpy as np

from .masks import bayer
from .util import fft_autocorr, gaussian2d


def _fftconv_same(a, b):
    sa = np.array(a.shape); sb = np.array(b.shape); full = sa + sb - 1
    c = np.fft.irfft2(np.fft.rfft2(a, full) * np.fft.rfft2(b, full), full)
    s = (sb - 1) // 2
    return c[s[0]:s[0] + sa[0], s[1]:s[1] + sa[1]]


def _add_kernel(filt, cpp, y, x, a, R):
    H, W = filt.shape
    y0, y1 = max(0, y - R), min(H, y + R + 1)
    x0, x1 = max(0, x - R), min(W, x + R + 1)
    ky0, kx0 = y0 - (y - R), x0 - (x - R)
    filt[y0:y1, x0:x1] += a * cpp[ky0:ky0 + (y1 - y0), kx0:kx0 + (x1 - x0)]


def dbs(g, sigma=1.2, radius=3, max_passes=6):
    g = np.asarray(g, dtype=np.float64)
    H, W = g.shape
    hp = (g > np.tile(bayer(8), (H // 8 + 1, W // 8 + 1))[:H, :W]).astype(np.float64)
    p = gaussian2d(sigma, radius)
    cpp = fft_autocorr(p)
    R = cpp.shape[0] // 2
    cpp_c = cpp[R, R]
    e = hp - g
    filt = _fftconv_same(e, cpp)

    for _ in range(max_passes):
        changed = 0
        for y in range(H):
            for x in range(W):
                a = 1.0 - 2.0 * hp[y, x]
                best_d = 2 * a * filt[y, x] + cpp_c   # toggle
                best = ("toggle", 0, 0)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if dy == 0 and dx == 0:
                            continue
                        ny, nx = y + dy, x + dx
                        if not (0 <= ny < H and 0 <= nx < W):
                            continue
                        if hp[ny, nx] == hp[y, x]:
                            continue
                        d = (2 * a * filt[y, x] - 2 * a * filt[ny, nx]
                             + 2 * cpp_c - 2 * cpp[R + dy, R + dx])
                        if d < best_d:
                            best_d, best = d, ("swap", dy, dx)
                if best_d < -1e-9:
                    if best[0] == "toggle":
                        hp[y, x] += a; e[y, x] += a
                        _add_kernel(filt, cpp, y, x, a, R)
                    else:
                        _, dy, dx = best
                        ny, nx = y + dy, x + dx
                        hp[y, x] += a; e[y, x] += a
                        _add_kernel(filt, cpp, y, x, a, R)
                        hp[ny, nx] -= a; e[ny, nx] -= a
                        _add_kernel(filt, cpp, ny, nx, -a, R)
                    changed += 1
        if changed == 0:
            break
    return hp.astype(np.uint8)
