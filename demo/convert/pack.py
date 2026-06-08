"""Output packing. Reuses boxlib so frames stay byte-identical to the DOS player
(PLAYER.EXE / TEXTPLAY.EXE consume the same 2000-byte PXM frame)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import boxlib  # noqa: E402

W, H = boxlib.W, boxlib.H  # 160, 100


def pack(binary):
    """binary (100,160) {0,1} -> 2000-byte box-pixel frame."""
    if binary.shape != (H, W):
        raise ValueError(f"pack expects {(H, W)}, got {binary.shape}")
    return boxlib.pack(binary.astype(int).tolist())


def preview_gray(binary):
    """Faithful 640x400 render of exactly what the DOS player would show."""
    fb, w, h = boxlib.render_fb_1bpp(pack(binary))
    g = np.frombuffer(boxlib.unpack_1bpp_to_gray(fb, w, h), dtype=np.uint8)
    return g.reshape(h, w)
