"""Threshold masks for ordered dithering: Bayer + blue-noise (void-and-cluster).

Blue noise is generated once via Ulichney's void-and-cluster and cached to disk;
it is temporally STABLE (fixed mask), which avoids the frame-to-frame 'boiling'
of error diffusion on video."""
import os

import numpy as np

from .util import toroidal_gaussian

CACHE = os.path.join(os.path.dirname(__file__), "cache")


def bayer(n):
    """n in {2,4,8} -> threshold matrix in [0,1)."""
    m = np.array([[0, 2], [3, 1]], dtype=np.float64)
    size = 2
    while size < n:
        m = np.block([[4 * m, 4 * m + 2], [4 * m + 3, 4 * m + 1]])
        size *= 2
    return (m + 0.5) / (n * n)


def _void_and_cluster(size, sigma, seed):
    rng = np.random.default_rng(seed)
    N = size * size
    n0 = max(1, N // 10)
    flat = rng.permutation(N)[:n0]
    binary = np.zeros((size, size), dtype=np.float64)
    binary.flat[flat] = 1.0

    while True:  # make the initial pattern a prototype (tightest cluster -> largest void)
        d = toroidal_gaussian(binary, sigma)
        cl = np.where(binary == 1, d, -np.inf).argmax()
        binary.flat[cl] = 0.0
        d = toroidal_gaussian(binary, sigma)
        vo = np.where(binary == 0, d, np.inf).argmin()
        binary.flat[vo] = 1.0
        if vo == cl:
            break

    rank = np.zeros((size, size), dtype=np.float64)
    work = binary.copy()
    ones = int(work.sum())
    for r in range(ones - 1, -1, -1):  # phase 1: remove tightest clusters
        d = toroidal_gaussian(work, sigma)
        c = np.where(work == 1, d, -np.inf).argmax()
        work.flat[c] = 0.0
        rank.flat[c] = r
    work = binary.copy()
    for r in range(ones, N):          # phase 2: fill largest voids
        d = toroidal_gaussian(work, sigma)
        v = np.where(work == 0, d, np.inf).argmin()
        work.flat[v] = 1.0
        rank.flat[v] = r
    return (rank + 0.5) / N


def blue_noise(size=64, sigma=1.5, seed=0):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"bluenoise_{size}_{seed}.npy")
    if os.path.exists(path):
        return np.load(path)
    m = _void_and_cluster(size, sigma, seed)
    np.save(path, m)
    return m
