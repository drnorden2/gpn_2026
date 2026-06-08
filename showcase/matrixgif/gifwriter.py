"""Assemble RGB frames into an optimized, looping animated GIF (Pillow only).

For composites with a static background (a photo) and a small moving region (the
screen), `shared_palette=True` quantizes every frame against ONE palette so the
background bytes are identical frame-to-frame — Pillow then stores only the
changed sub-rectangle per frame, shrinking the file by ~10-30x."""
from PIL import Image


def save_gif(frames, path, fps=12, loop=0, colors=128, shared_palette=True):
    if not frames:
        raise ValueError("no frames to write")
    duration = int(round(1000.0 / fps))
    if shared_palette:
        # palette from a mid-clip frame (has both background + lit screen)
        ref = frames[len(frames) // 2].convert(
            "P", palette=Image.ADAPTIVE, colors=colors)
        pal = [f.quantize(palette=ref, dither=Image.Dither.NONE) for f in frames]
    else:
        pal = [f.convert("P", palette=Image.ADAPTIVE, colors=colors) for f in frames]
    pal[0].save(path, save_all=True, append_images=pal[1:], duration=duration,
                loop=loop, optimize=True, disposal=1)
    return path
