#!/usr/bin/env python3
"""Showcase GIF — project output composited into a REAL Compaq Portable III photo.

Three input modes:

  --src glob           source PNG frames -> 1-bit convert pipeline -> amber -> composite
  --src glob --shade   source PNG frames -> shade.encode_frame() 3-level -> composite
                         (same path as the live streaming client; use for DOOM)
  --cap file           pre-encoded .CAP movie (PXM1, 4000B half-glyph pages) -> composite

Per-frame, exactly the project's display pipeline drives the screen area; the result is
perspective-warped into the screen quad of the Compaq photo.

Output (GIF + the photo) lands in build/ and is git-ignored — no binaries committed.

  /usr/bin/python3 showcase/render_composite.py
  /usr/bin/python3 showcase/render_composite.py --src 'demo/doom/play/*.png' --shade --out build/compaq_doom.gif
  /usr/bin/python3 showcase/render_composite.py --cap demo/dosroot/MATRIX_HS.CAP --out build/compaq_mxhs.gif
"""
import argparse
import glob
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "demo"))    # boxlib + convert + render + shade
sys.path.insert(0, HERE)

import convert                                                     # noqa: E402
import render as _render                                           # noqa: E402
import shade as _shade                                             # noqa: E402
from caption import preview as _preview                           # noqa: E402
from matrixgif import gifwriter, plasma                           # noqa: E402

# Screen glass quad for the hardware photo (TL,TR,BR,BL), 1592x2006 full-res.
DEFAULT_PHOTO = os.path.join(HERE, "build", "compaq_photo.jpg")
DEFAULT_QUAD = [(355, 284), (1245, 284), (1245, 762), (355, 762)]
DEFAULT_SRC = os.path.join(ROOT, "demo", "source_frames", "*.png")


def find_coeffs(dst_quad, src_rect):
    """PIL PERSPECTIVE coeffs mapping output (dst) coords -> input (src) coords."""
    m = []
    for (dx, dy), (sx, sy) in zip(dst_quad, src_rect):
        m.append([dx, dy, 1, 0, 0, 0, -sx * dx, -sx * dy])
        m.append([0, 0, 0, dx, dy, 1, -sy * dx, -sy * dy])
    A = np.array(m, dtype=float)
    B = np.array(src_rect, dtype=float).reshape(8)
    return np.linalg.solve(A, B)


def composite(photo, screen, quad):
    """Warp `screen` (RGB PIL Image) into `quad` of `photo` (RGB PIL Image) and paste."""
    W, H = photo.size
    sw, sh = screen.size
    src_rect = [(0, 0), (sw, 0), (sw, sh), (0, sh)]
    coeffs = find_coeffs(quad, src_rect)
    warped = screen.transform((W, H), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    mask = Image.new("L", (sw, sh), 255).transform(
        (W, H), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    out = photo.copy()
    out.paste(warped, (0, 0), mask)
    return out


def pick_frames(pattern, n):
    files = sorted(glob.glob(pattern))
    if not files:
        raise FileNotFoundError(f"no source frames at {pattern}")
    if n >= len(files):
        return files
    return [files[round(i * (len(files) - 1) / (n - 1))] for i in range(n)]


def pick_cap_frames(all_frames, n):
    total = len(all_frames)
    if n >= total:
        return all_frames
    return [all_frames[round(i * (total - 1) / (n - 1))] for i in range(n)]


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames", type=int, default=72, help="frames in the GIF")
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--profile", default="stable_video",
                    help="convert profile (stable_video|legible|atkinson|bluenoise|...)")
    ap.add_argument("--invert", action="store_true",
                    help="bright figure on dark (1-bit PNG src mode only)")
    ap.add_argument("--shade", action="store_true",
                    help="use shade.encode_frame() 3-level render for --src PNGs "
                         "(the live-stream path, not the 1-bit convert pipeline)")
    ap.add_argument("--max-width", type=int, default=900,
                    help="downscale the photo for a smaller GIF (0 = full res)")
    ap.add_argument("--photo", default=DEFAULT_PHOTO)
    ap.add_argument("--src", default=DEFAULT_SRC, help="glob of source PNG frames")
    ap.add_argument("--cap", default=None,
                    help="pre-encoded .CAP movie (PXM1 half-glyph captioned); overrides --src")
    ap.add_argument("--shadecap", default=None,
                    help="pre-encoded .CAP of shaded frames from capture_stream.py; "
                         "rendered via render_vram (exact hardware output)")
    ap.add_argument("--quad", default=None,
                    help="override screen quad 'x0,y0;x1,y1;x2,y2;x3,y3' (TL;TR;BR;BL)")
    ap.add_argument("--out", default=os.path.join(HERE, "build", "compaq_matrix_photo.gif"))
    args = ap.parse_args()

    if not os.path.exists(args.photo):
        ap.error(f"photo not found: {args.photo} (download it first — see README)")

    photo = Image.open(args.photo).convert("RGB")
    quad = (DEFAULT_QUAD if not args.quad else
            [tuple(int(v) for v in p.split(",")) for p in args.quad.split(";")])
    if args.max_width and photo.width > args.max_width:
        s = args.max_width / photo.width
        photo = photo.resize((args.max_width, round(photo.height * s)))
        quad = [(round(x * s), round(y * s)) for x, y in quad]

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    out_frames = []

    if args.shadecap:
        all_pages = _preview.read_cap(args.shadecap)
        selected = pick_cap_frames(all_pages, args.frames)
        cfg = _render.RenderConfig(shading="halfcell", look="plasma")
        print(f"rendering {len(selected)} frames from {args.shadecap} (shaded/render_vram) ...")
        for i, page in enumerate(selected):
            rgb = _render.render_vram(page, cfg)
            screen = Image.fromarray(rgb)
            out_frames.append(composite(photo, screen, quad))
            if (i + 1) % 12 == 0:
                print(f"  {i + 1}/{len(selected)}")
    elif args.cap:
        all_pages = _preview.read_cap(args.cap)
        selected = pick_cap_frames(all_pages, args.frames)
        print(f"rendering {len(selected)} frames from {args.cap} (half-glyph/plasma) ...")
        for i, page in enumerate(selected):
            rgb = _preview.render_page(page, look="plasma")
            screen = Image.fromarray(rgb)
            out_frames.append(composite(photo, screen, quad))
            if (i + 1) % 12 == 0:
                print(f"  {i + 1}/{len(selected)}")
    elif args.shade:
        cfg = _render.RenderConfig(shading="halfcell", look="plasma")
        files = pick_frames(args.src, args.frames)
        print(f"rendering {len(files)} frames (shade/halfcell — live-stream path) ...")
        for i, f in enumerate(files):
            luma = _shade.clahe_frame(_shade.linear_luma(f)) ** 0.42
            page = _shade.encode_frame(luma)
            rgb = _render.render_vram(page, cfg)
            out_frames.append(composite(photo, Image.fromarray(rgb), quad))
            if (i + 1) % 12 == 0:
                print(f"  {i + 1}/{len(files)}")
    else:
        profile = dict(convert.PROFILES.get(args.profile, {"dither": args.profile}))
        if args.invert:
            profile["invert"] = True
        files = pick_frames(args.src, args.frames)
        print(f"rendering {len(files)} frames (profile={args.profile}, "
              f"invert={args.invert}) ...")
        for i, f in enumerate(files):
            binary = convert.run(f, profile, frame=i)        # (100,160) {0,1}
            gray = convert.preview_gray(binary)              # (400,640) DOS render
            out_frames.append(composite(photo, plasma.colorize(gray), quad))
            if (i + 1) % 12 == 0:
                print(f"  {i + 1}/{len(files)}")

    gifwriter.save_gif(out_frames, args.out, fps=args.fps)
    kb = os.path.getsize(args.out) // 1024
    print(f"wrote {args.out}  ({len(out_frames)} frames, {kb} KB)")


if __name__ == "__main__":
    main()
