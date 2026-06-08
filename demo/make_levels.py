#!/usr/bin/env /usr/bin/python3
"""Generate LEVELS.SHD — a hardware CALIBRATION pattern for the plasma's 3 shaded
levels. Three solid full-height blocks of KNOWN attribute bytes so the operator can
read off the real glass which ink is brighter (the model's polarity is unconfirmed
and has flip-flopped — THIS pattern settles it):

    [ attr 0x07 ] [ attr 0x0F ] [ OFF / black ]
      LEFT          MIDDLE         RIGHT

Solid block = every box-pixel lit (char 0xFF) at that cell's attr; OFF = no pixels
lit. Backgrounds stay 0 (no bit-7/blink). Each block is labelled by its ATTR BYTE,
not a guessed level — the operator reports which of LEFT/MIDDLE is brighter. Output:
a 1-frame PXM1 shaded movie (4000-B) that TEXTPLAY loops, plus an annotated preview.
"""
import os
import struct

import numpy as np
from PIL import Image, ImageDraw

import render

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
ROWS, COLS = render.ROWS, render.COLS            # 25 x 80

# (col0, col1, attr_byte, label) — full-height blocks, 0x07 LEFT / 0x0F MIDDLE / off RIGHT
BLOCKS = [(2, 26, 0x07, "0x07"), (29, 53, 0x0F, "0x0F"), (56, 78, 0x00, "OFF")]


def build_frame():
    char = np.zeros((ROWS, COLS), np.uint8)
    attr = np.zeros((ROWS, COLS), np.uint8)
    for c0, c1, a, _ in BLOCKS:
        if a != 0x00:                            # lit block: all box-pixels on at ink `a`
            char[:, c0:c1] = 0xFF
            attr[:, c0:c1] = a
        # off block: char/attr stay 0 (black)
    page = np.empty((ROWS * COLS, 2), np.uint8)
    page[:, 0] = char.reshape(-1)
    page[:, 1] = attr.reshape(-1)
    return page.tobytes()


def main():
    os.makedirs(BUILD, exist_ok=True)
    frame = build_frame()
    assert (np.frombuffer(frame, np.uint8)[1::2] & 0x80).sum() == 0, "bit-7/blink set!"

    binpath = os.path.join(BUILD, "levels.bin")
    with open(binpath, "wb") as f:
        f.write(b"PXM1" + struct.pack("<HH", 1, len(frame)))
        f.write(frame)
    print(f"WROTE {binpath}  (1 x {len(frame)} B shaded)")

    cfg = render.RenderConfig(geometry="x4", shading="halfcell", look="plasma")
    box, attrs = render.read_movie(binpath)[0]
    img = Image.fromarray(render.render_frame(box, attrs, cfg=cfg))
    # annotate each block with its attr byte + the model's CURRENT predicted intensity
    d = ImageDraw.Draw(img)
    pred = {a: render._FG_HALF[a & 0x0F] for _, _, a, _ in BLOCKS}
    for c0, c1, a, lab in BLOCKS:
        x = (c0 + c1) * 8 // 2 - 28                       # cell col -> px (x4, 8px/cell), centred
        d.text((x, 6), lab, fill=(255, 255, 255))
        d.text((x, 18), f"~{pred[a]:.2f}?", fill=(180, 180, 180))
    d.text((6, 384), "MODEL PREDICTION - confirm which is brighter on the plasma",
           fill=(120, 120, 120))
    img.save(os.path.join(BUILD, "levels_preview.png"))
    print(f"PREVIEW {os.path.join(BUILD, 'levels_preview.png')}  "
          f"(LEFT 0x07 ~{pred[0x07]:.2f} | MIDDLE 0x0F ~{pred[0x0F]:.2f} | RIGHT off)")


if __name__ == "__main__":
    main()
