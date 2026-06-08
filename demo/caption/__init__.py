"""Captioned box-pixel movies — real ROM-font text composited over the box image.

Enabled by the half-font + inverse-video scheme (concepts/half-font-inversion.md):
box glyphs live in character codes 128..255 and the inverse-video attribute reaches
all 256 box patterns, which frees codes 0..127 for the ROM ASCII font — so letters
and box-graphics coexist in one text-mode frame.

  halffont  : box pattern <-> (char, attr) half-font cell mapping (the single source
              of truth the .CAP encoder, the preview renderer, and the C player's
              font layout all agree on).
  track     : parse a caption file + bake centered ASCII captions onto a frame.
  preview   : Mac-side faithful render of a .CAP page/movie (verification).
"""
from . import halffont, track

__all__ = ["halffont", "track"]
