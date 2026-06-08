"""A/B contact sheet — render one source frame through many profiles, tile with
labels. The standard way to tune dithering by eye instead of guessing."""
from PIL import Image, ImageDraw

from .pack import preview_gray
from .pipeline import run


def render(src, profile, frame=0):
    return preview_gray(run(src, profile, frame))


def sheet(src, items, cols=3, scale=0.5, out="contact.png"):
    """items: list of (label, profile). Renders each and tiles into one PNG."""
    tiles = []
    for label, prof in items:
        im = Image.fromarray(render(src, prof)).convert("L")
        w, h = im.size
        tiles.append((label, im.resize((int(w * scale), int(h * scale)))))
    tw, th = tiles[0][1].size
    pad, labelh = 4, 14
    rows = (len(tiles) + cols - 1) // cols
    W = cols * (tw + pad) + pad
    H = rows * (th + labelh + pad) + pad
    canvas = Image.new("L", (W, H), 40)
    d = ImageDraw.Draw(canvas)
    for i, (label, im) in enumerate(tiles):
        r, c = divmod(i, cols)
        x = pad + c * (tw + pad)
        y = pad + r * (th + labelh + pad)
        d.text((x + 2, y + 2), label, fill=255)
        canvas.paste(im, (x, y + labelh))
    canvas.save(out)
    return out
