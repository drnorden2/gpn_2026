"""Small numpy image helpers (no scipy dependency)."""
import numpy as np


def gaussian_kernel1d(sigma):
    r = max(1, int(round(3 * sigma)))
    x = np.arange(-r, r + 1, dtype=np.float64)
    k = np.exp(-(x * x) / (2 * sigma * sigma))
    return k / k.sum()


def gaussian_blur(img, sigma, mode="reflect"):
    """Separable Gaussian blur of a 2D float image."""
    if sigma <= 0:
        return np.asarray(img, dtype=np.float64)
    k = gaussian_kernel1d(sigma)
    pad = len(k) // 2
    a = np.pad(img, ((0, 0), (pad, pad)), mode=mode)
    a = np.apply_along_axis(lambda m: np.convolve(m, k, mode="valid"), 1, a)
    a = np.pad(a, ((pad, pad), (0, 0)), mode=mode)
    a = np.apply_along_axis(lambda m: np.convolve(m, k, mode="valid"), 0, a)
    return a


def gaussian2d(sigma, radius):
    """Normalized 2D Gaussian of size (2*radius+1)^2."""
    x = np.arange(-radius, radius + 1, dtype=np.float64)
    g1 = np.exp(-(x * x) / (2 * sigma * sigma))
    g = np.outer(g1, g1)
    return g / g.sum()


def fft_autocorr(p):
    """Full 2D autocorrelation of kernel p via FFT (for DBS filter cpp)."""
    n = [s * 2 - 1 for s in p.shape]
    P = np.fft.rfft2(p, n)
    ac = np.fft.irfft2(P * np.conj(P), n)
    return np.fft.fftshift(ac)


def toroidal_gaussian(binary, sigma):
    """Wrap-around Gaussian-filtered density of a binary pattern (void-and-cluster)."""
    H, W = binary.shape
    yy = np.fft.fftfreq(H)[:, None]
    xx = np.fft.fftfreq(W)[None, :]
    g = np.exp(-2 * (np.pi * sigma) ** 2 * (yy * yy + xx * xx))
    return np.fft.ifft2(np.fft.fft2(binary) * g).real
