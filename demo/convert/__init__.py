"""Modular modern-image -> 1-bit box-pixel conversion for the Portable III demo.

Stages (each switchable via a profile dict): luma | tone | resample | dither | pack.
See profiles.PROFILES for presets; pipeline.run(src, profile) returns a binary
(100,160) frame; pack.pack() makes the 2000-byte DOS frame."""
from .dither import MODES as DITHER_MODES
from .pack import pack, preview_gray
from .pipeline import DEFAULTS, run
from .profiles import PROFILES

__all__ = ["run", "pack", "preview_gray", "PROFILES", "DITHER_MODES", "DEFAULTS"]
