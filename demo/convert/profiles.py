"""Named presets — curated stage combinations. Each is a full pipeline profile."""

PROFILES = {
    # the current shipping behavior: perceptual-space Floyd-Steinberg, no tone
    "legacy_fs": {"space": "perceptual", "resample": "box", "dither": "fs",
                  "tone": []},

    # cheapest win: same FS but gamma-correct (linear light)
    "linear_fs": {"space": "linear", "resample": "lanczos", "dither": "fs"},

    # crisp, high-contrast, clean midtones — best for title/HUD/legibility
    "atkinson": {"space": "linear", "resample": "lanczos", "dither": "atkinson",
                 "tone": [{"op": "autocontrast", "lo": 1, "hi": 1}]},

    # legibility push: local contrast + edges, then Atkinson
    "legible": {"space": "linear", "resample": "lanczos", "dither": "atkinson",
                "tone": [{"op": "clahe", "clip": 3.0},
                         {"op": "unsharp", "radius": 1.2, "amount": 0.8}]},

    # smooth detail (stills): wide-kernel diffusion
    "smooth_stucki": {"space": "linear", "resample": "lanczos", "dither": "stucki"},

    # temporally STABLE — best for motion (no boiling)
    "bluenoise": {"space": "linear", "resample": "lanczos", "dither": "bluenoise"},
    "stable_video": {"space": "linear", "resample": "lanczos", "dither": "bluenoise_t",
                     "tone": [{"op": "clahe", "clip": 2.5}]},

    # ordered/retro
    "bayer8": {"space": "linear", "resample": "lanczos", "dither": "bayer8"},

    # quality ceiling (slow, offline hero frames)
    "max_dbs": {"space": "linear", "resample": "lanczos", "dither": "dbs",
                "tone": [{"op": "clahe", "clip": 3.0}],
                "dither_args": {"dbs_passes": 6}},

    # EDGE-PROTECTED WASHOUT (JPEG-ish denoise): full dither near edges, flatten the
    # rest -> calmer image + flat regions are delta-stable (sparse transfers).
    "edge_calm": {"space": "linear", "resample": "lanczos", "dither": "bluenoise_t",
                  "tone": [{"op": "clahe", "clip": 2.5}],
                  "edges": {"method": "sobel", "thresh": 0.10, "halo": 3,
                            "washout": 0.6, "target": "local", "blur": 2.0,
                            "ink": False}},

    # ROTOSCOPE / LINE-ART ("Take On Me"): NO dither (dither is what flickers on
    # video). Hard contrast -> wash non-edge interiors FULLY to white -> plain
    # threshold -> DARK ink outlines. Result: flat white field + crisp black figure,
    # flicker-free (~2% cell change/frame on this clip vs ~70% dithered) => also the
    # sparsest transfers. This is the version that actually works for *video*.
    "roto": {"space": "linear", "resample": "lanczos", "dither": "threshold",
             "tone": [{"op": "autocontrast", "lo": 4, "hi": 4}, {"op": "clahe", "clip": 2.0}],
             "edges": {"method": "sobel", "thresh": 0.10, "halo": 1,
                       "washout": 1.0, "target": "white", "ink": True, "ink_value": 0}},

    # OBJECT-DITHER: dither where there's tone/detail (objects show shading), snap flat
    # regions to solid (clean bg, no flicker), THIN edge ink (halo 0). The "dither the
    # individual objects" recipe.
    "objdither": {"space": "linear", "resample": "lanczos", "dither": "bluenoise_t",
                  "tone": [{"op": "autocontrast", "lo": 2, "hi": 2}, {"op": "clahe", "clip": 2.5}],
                  "edges": {"method": "sobel", "thresh": 0.12, "halo": 0,
                            "target": "adaptive", "detail_thresh": 0.06, "detail_radius": 2,
                            "ink": True, "ink_value": 0}},

    # VIDEO-STABLE: the recipe that actually survives MOTION *and* keeps photographic
    # tone. Two independent anti-flicker measures vs objdither:
    #   1. STATIC ordered dither (bayer8) — the pattern is locked to SCREEN position,
    #      so an unchanged tone => identical bits => 0 churn. bluenoise_t varies the
    #      pattern over time ON PURPOSE, which is exactly what boils. With a static
    #      dither, flat regions DON'T boil — so there is no need to "wash"/snap them
    #      to solid (the objdither washout did, which CRUSHED flat mid-grey skin to
    #      black and destroyed the face). No edges/washout stage at all here.
    #   2. tone=[] here: brightness is normalized GLOBALLY over the whole clip by the
    #      encoder (encode_stable.py: fixed black/white points, default 0.10/0.82) —
    #      not per-frame autocontrast/CLAHE, which pumped brightness frame to frame.
    # Result on the Matrix white-room clip: churn ~0.05 (vs 0.48 objdither, 0.01 roto)
    # WITH real dithered facial shading. The white point clips the room to clean white.
    "vstable": {"space": "linear", "resample": "lanczos", "dither": "bayer8",
                "tone": []},
}
