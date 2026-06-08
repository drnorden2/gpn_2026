// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

#ifndef DOSBOX_BOXSTREAM_BOX_ENCODE_H
#define DOSBOX_BOXSTREAM_BOX_ENCODE_H

#include <array>
#include <cstdint>

// Box-pixel encoder for the Compaq Portable III streaming format.
//
// A 160x100 monochrome image is packed into an 80x25 page of "box" cells, one
// byte per cell. Each cell encodes a 2-wide x 4-tall grid of on/off boxes:
//
//   bit = row * 2 + col   (row 0..3 top->bottom, col 0..1 left->right)
//   bit0=TL bit1=TR bit2 bit3 bit4 bit5 bit6=BL bit7=BR
//
// This matches the single source of truth in compaq-portable/demo/boxlib.py
// (pack / load_dithered) byte-for-byte, so frames produced here are
// interchangeable with that pipeline and the DOS-side renderer.

namespace BoxStream {

constexpr int ImageWidth  = 160;
constexpr int ImageHeight = 100;
constexpr int PageCols    = 80;
constexpr int PageRows    = 25;
constexpr int FrameBytes  = PageCols * PageRows; // 2000

using Frame = std::array<uint8_t, FrameBytes>;

// 160x100 grayscale (0..255) -> 160x100 1-bit (0/1) via Floyd-Steinberg
// error diffusion with a 128 threshold. Mirrors boxlib.load_dithered exactly.
using Grayscale = std::array<uint8_t, ImageWidth * ImageHeight>;
using Mono      = std::array<uint8_t, ImageWidth * ImageHeight>;

Mono FloydSteinbergDither(const Grayscale& gray);

// Ordered dithers: a fixed threshold mask, so they are TEMPORALLY STABLE -- a
// static region encodes to the same bits every frame (no error-diffusion
// "boiling" on motion). Per the project's convert/ findings these are the right
// choice for live video. Bayer8 is a recursive 8x8 matrix; BlueNoise uses an
// embedded 64x64 void-and-cluster mask (best quality, least structured).
Mono BayerDither(const Grayscale& gray);
Mono BlueNoiseDither(const Grayscale& gray);

// Atkinson error diffusion: spreads only 6/8 of the error (drops 2/8), giving
// crisp, high-contrast edges and clean midtones. Best for title/HUD legibility
// (the convert/ `atkinson`/`legible` profiles). Like FS, it "boils" on motion.
Mono AtkinsonDither(const Grayscale& gray);

// 160x100 1-bit image (any non-zero == on) -> 2000-byte box page.
// Mirrors boxlib.pack exactly.
Frame PackBoxes(const Mono& mono);

// --- Shaded (per-cell half-intensity) encoding ------------------------------
//
// The plasma's real tonal lever: each 80x25 cell carries, besides its 2x4 box
// PATTERN (char byte), a per-cell amber LEVEL in the CGA attribute byte. HARDWARE-
// CONFIRMED 2026-06-07: the panel lights box-pixels at ONE intensity per cell over a
// BLACK background == 3 levels. The attribute is a FULL byte with the high (background)
// nibble FORCED to 0, so bit 7 (BLINK) is never set:
//   off=0x00(0.00)   dim=0x0F(~0.50, fg=F bit3=1)   full=0x07(1.00, fg=7 bit3=0).
// POLARITY settled on real glass via the Matrix clip (mid skin must be darker than the
// white room): the intensity bit DIMS (seasip half-intensity), so fg=7 is FULL and
// fg=F is DIM (an intermediate inverted note made skin glow brighter than the room).
// Byte-identical to demo/shade.py so demo/render.py (the one shader, used by the player
// too) renders it the same. 4000 bytes, char/attr interleaved. NB the old 4-level model
// (0x8/0x7/0xF in both nibbles) boiled to 3 levels + BLINK on real glass -- do not revive.

constexpr int ShadedBytes = PageCols * PageRows * 2; // 4000
using ShadedPage = std::array<uint8_t, ShadedBytes>;

// Per-cell block-truncation on PERCEPTUAL-space grayscale (0..255): split each
// cell's 8 sub-pixels at their mean into a foreground/background group, quantise
// each to the nearest amber level. A near-flat cell (sub-pixel span < var_thresh,
// in 0..255) collapses to a SOLID cell at its mean level (char 0xFF) so smooth
// regions are carried by the stable amber level, not a boiling box pattern.
// Mirrors shade.py encode_frame exactly. var_thresh default 26 ~= 0.10 * 255.
ShadedPage PackShaded(const Grayscale& perceptual_gray, int var_thresh = 26);

} // namespace BoxStream

#endif // DOSBOX_BOXSTREAM_BOX_ENCODE_H
