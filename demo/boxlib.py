"""Shared spec for the text-mode "box-pixel" video demo.

Maps a 160x100 monochrome image <-> a 2000-byte frame (80x25 cells, each cell
encoding a 2-wide x 4-tall grid of boxes as one byte).

Bit order within a cell byte:  bit = row*2 + col
  row = 0..3  top -> bottom
  col = 0..1  left -> right
  bit0=TL bit1=TR bit2 bit3 bit4 bit5 bit6=BL bit7=BR

This file is the single source of truth: encode.py packs with pack(), the DOS
renderer (render.asm) expands each byte the same way, and run_demo.py rebuilds
the expected framebuffer with render_fb() to assert the DOS output byte-for-byte.
"""

import os
import subprocess
import tempfile

W, H = 160, 100          # sub-pixel resolution
COLS, ROWS = 80, 25      # cells
FRAME_BYTES = COLS * ROWS  # 2000


def gen_image():
    """A recognizable 160x100 test pattern as rows of 0/1 ints."""
    img = [[0] * W for _ in range(H)]

    def put(x, y):
        if 0 <= x < W and 0 <= y < H:
            img[y][x] = 1

    # 2px border
    for x in range(W):
        put(x, 0); put(x, 1); put(x, H - 2); put(x, H - 1)
    for y in range(H):
        put(0, y); put(1, y); put(W - 2, y); put(W - 1, y)

    # circle outline, centre (80,50) r=40
    cx0, cy0, r = W // 2, H // 2, 40
    for y in range(H):
        for x in range(W):
            d2 = (x - cx0) ** 2 + (y - cy0) ** 2
            if (r - 1) ** 2 <= d2 <= (r + 1) ** 2:
                put(x, y)

    # full-width X
    for t in range(W):
        y = (t * H) // W
        put(t, y); put(t, H - 1 - y)

    # 4px checker block, top-left interior
    for y in range(4, 28):
        for x in range(4, 28):
            if ((x >> 2) + (y >> 2)) & 1:
                put(x, y)

    return img


def pack(img):
    """160x100 image -> 2000-byte frame."""
    out = bytearray(FRAME_BYTES)
    for cy in range(ROWS):
        for cx in range(COLS):
            b = 0
            for row in range(4):
                for col in range(2):
                    if img[cy * 4 + row][cx * 2 + col]:
                        b |= 1 << (row * 2 + col)
            out[cy * COLS + cx] = b
    return bytes(out)


def render_fb(frame, box=2):
    """Mirror the DOS renderer exactly: 2000-byte frame -> grayscale framebuffer
    (0/255). box=2 -> 320x200 (VGA mode 13h demo). box=4 -> 640x400 (Portable III).
    """
    fbw, fbh = COLS * 2 * box, ROWS * 4 * box
    fb = bytearray(fbw * fbh)
    for cy in range(ROWS):
        for cx in range(COLS):
            b = frame[cy * COLS + cx]
            for bit in range(8):
                if b & (1 << bit):
                    col, row = bit & 1, bit >> 1
                    px0 = cx * 2 * box + col * box
                    py0 = cy * 4 * box + row * box
                    for dy in range(box):
                        base = (py0 + dy) * fbw + px0
                        for dx in range(box):
                            fb[base + dx] = 255
    return bytes(fb), fbw, fbh


def lut_1bpp():
    """256x16 LUT mirroring render.c: entry N, row r (0..15) -> 8px 1bpp byte
    (MSB = leftmost pixel). col0 = left 4px (0xF0), col1 = right 4px (0x0F)."""
    lut = []
    for n in range(256):
        rows = []
        for r in range(16):
            brow = r >> 2
            left = 0xF0 if (n >> (brow * 2)) & 1 else 0
            right = 0x0F if (n >> (brow * 2 + 1)) & 1 else 0
            rows.append(left | right)
        lut.append(rows)
    return lut


def render_fb_1bpp(frame):
    """Mirror render.c exactly: 2000-byte frame -> 32000-byte 1bpp 640x400 fb.
    Each cell is one byte wide (8px), so byte column == cell column cx."""
    lut = lut_1bpp()
    stride = COLS  # 80 bytes per scanline
    fb = bytearray(stride * 400)
    for cy in range(ROWS):
        for cx in range(COLS):
            rows = lut[frame[cy * COLS + cx]]
            for r in range(16):
                fb[(cy * 16 + r) * stride + cx] = rows[r]
    return bytes(fb), 640, 400


def unpack_1bpp_to_gray(fb, w=640, h=400):
    """1bpp framebuffer (MSB=left) -> 8-bit grayscale (0/255) for PNG export."""
    stride = w // 8
    out = bytearray(w * h)
    for y in range(h):
        for bx in range(stride):
            b = fb[y * stride + bx]
            if b:
                for i in range(8):
                    if b & (0x80 >> i):
                        out[y * w + bx * 8 + i] = 255
    return bytes(out)


def _load_gray(path):
    """Decode any image (HEIC/PNG/JPG...) -> 160x100 8-bit grayscale via ImageMagick."""
    fd, tmp = tempfile.mkstemp(suffix=".gray")
    os.close(fd)
    try:
        subprocess.run(
            ["magick", path, "-colorspace", "Gray", "-resize", f"{W}x{H}!",
             "-depth", "8", f"gray:{tmp}"], check=True)
        data = open(tmp, "rb").read()
    finally:
        os.unlink(tmp)
    if len(data) == 2 * W * H:        # 16-bit gray (HDR source): take high byte
        data = data[0::2]
    if len(data) != W * H:
        raise ValueError(f"expected {W * H} gray bytes, got {len(data)}")
    return data


def load_dithered(path):
    """Real image -> 160x100 1-bit via Floyd-Steinberg (pure Python, deterministic)."""
    data = _load_gray(path)
    g = [[float(data[y * W + x]) for x in range(W)] for y in range(H)]
    img = [[0] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            old = g[y][x]
            new = 255.0 if old >= 128.0 else 0.0
            img[y][x] = 1 if new else 0
            err = old - new
            if x + 1 < W:
                g[y][x + 1] += err * 7 / 16
            if y + 1 < H:
                if x > 0:
                    g[y + 1][x - 1] += err * 3 / 16
                g[y + 1][x] += err * 5 / 16
                if x + 1 < W:
                    g[y + 1][x + 1] += err * 1 / 16
    return img
