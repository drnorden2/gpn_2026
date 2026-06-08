// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

#include "box_encode.h"

#include <array>

#include "blue_noise.h"

namespace BoxStream {

// 8x8 Bayer threshold matrix, scaled to 0..255. Built once. The classic
// ordering: interleave the bits of y and (x^y), MSB-first, to get rank 0..63.
static const std::array<uint8_t, 64>& Bayer8()
{
	static const std::array<uint8_t, 64> m = [] {
		std::array<uint8_t, 64> out{};
		for (int y = 0; y < 8; ++y) {
			for (int x = 0; x < 8; ++x) {
				int rank = 0;
				for (int bit = 2; bit >= 0; --bit) {
					rank = (rank << 1) | ((y >> bit) & 1);
					rank = (rank << 1) | (((x ^ y) >> bit) & 1);
				}
				// rank 0..63 -> centered threshold in 0..255.
				out[y * 8 + x] = static_cast<uint8_t>((rank * 256 + 128) / 64);
			}
		}
		return out;
	}();
	return m;
}

Mono FloydSteinbergDither(const Grayscale& gray)
{
	// Work in floating point so error diffusion matches the reference
	// (boxlib.load_dithered) bit-for-bit.
	std::array<float, ImageWidth * ImageHeight> buf = {};
	for (int i = 0; i < ImageWidth * ImageHeight; ++i) {
		buf[i] = static_cast<float>(gray[i]);
	}

	Mono mono = {};

	for (int y = 0; y < ImageHeight; ++y) {
		for (int x = 0; x < ImageWidth; ++x) {
			const auto idx = y * ImageWidth + x;
			const auto old = buf[idx];
			const auto neu = (old >= 128.0f) ? 255.0f : 0.0f;

			mono[idx]      = (neu != 0.0f) ? 1 : 0;
			const auto err = old - neu;

			if (x + 1 < ImageWidth) {
				buf[idx + 1] += err * 7.0f / 16.0f;
			}
			if (y + 1 < ImageHeight) {
				if (x > 0) {
					buf[idx + ImageWidth - 1] += err * 3.0f / 16.0f;
				}
				buf[idx + ImageWidth] += err * 5.0f / 16.0f;
				if (x + 1 < ImageWidth) {
					buf[idx + ImageWidth + 1] += err * 1.0f / 16.0f;
				}
			}
		}
	}

	return mono;
}

Mono BayerDither(const Grayscale& gray)
{
	const auto& mask = Bayer8();
	Mono mono = {};
	for (int y = 0; y < ImageHeight; ++y) {
		for (int x = 0; x < ImageWidth; ++x) {
			const auto idx = y * ImageWidth + x;
			mono[idx] = gray[idx] > mask[(y & 7) * 8 + (x & 7)] ? 1 : 0;
		}
	}
	return mono;
}

Mono BlueNoiseDither(const Grayscale& gray)
{
	Mono mono = {};
	for (int y = 0; y < ImageHeight; ++y) {
		for (int x = 0; x < ImageWidth; ++x) {
			const auto idx = y * ImageWidth + x;
			const auto t = BlueNoise[(y % BlueNoiseSize) * BlueNoiseSize +
			                         (x % BlueNoiseSize)];
			mono[idx] = gray[idx] > t ? 1 : 0;
		}
	}
	return mono;
}

Mono AtkinsonDither(const Grayscale& gray)
{
	std::array<float, ImageWidth * ImageHeight> buf = {};
	for (int i = 0; i < ImageWidth * ImageHeight; ++i) {
		buf[i] = static_cast<float>(gray[i]);
	}

	Mono mono = {};

	// Atkinson kernel: 1/8 of the error to each of 6 neighbours; 2/8 dropped.
	static const struct { int dx, dy; } K[6] = {
	        {1, 0}, {2, 0}, {-1, 1}, {0, 1}, {1, 1}, {0, 2}};

	for (int y = 0; y < ImageHeight; ++y) {
		for (int x = 0; x < ImageWidth; ++x) {
			const auto idx = y * ImageWidth + x;
			const auto old = buf[idx];
			const auto neu = (old >= 128.0f) ? 255.0f : 0.0f;
			mono[idx]      = (neu != 0.0f) ? 1 : 0;
			const auto err = (old - neu) / 8.0f;

			for (const auto& k : K) {
				const int nx = x + k.dx;
				const int ny = y + k.dy;
				if (nx >= 0 && nx < ImageWidth && ny < ImageHeight) {
					buf[ny * ImageWidth + nx] += err;
				}
			}
		}
	}

	return mono;
}

Frame PackBoxes(const Mono& mono)
{
	Frame out = {};

	for (int cy = 0; cy < PageRows; ++cy) {
		for (int cx = 0; cx < PageCols; ++cx) {
			uint8_t b = 0;
			for (int row = 0; row < 4; ++row) {
				for (int col = 0; col < 2; ++col) {
					const auto px = (cy * 4 + row) * ImageWidth +
					                (cx * 2 + col);
					if (mono[px]) {
						b |= static_cast<uint8_t>(1 << (row * 2 + col));
					}
				}
			}
			out[cy * PageCols + cx] = b;
		}
	}

	return out;
}

// HARDWARE-CONFIRMED 3-level amber model (must match demo/render.py + demo/shade.py).
// The plasma in 23C6h half-intensity mode lights a cell's box-pixels at ONE intensity
// (full / half) over a BLACK background == 3 levels {off, dim, full}. The attribute is
// a FULL byte with the high (background) nibble FORCED to 0, so CGA bit 7 (BLINK) is
// NEVER set. The old 4-level (bg-nibble) model boiled to 3 levels + blink on real glass.
// POLARITY (settled on real glass 2026-06-07 via the Matrix clip -- Neo's mid-tone skin
// must be DARKER than the white-room background): the intensity bit DIMS (seasip
// half-intensity) -- fg=7 (bit3=0) is the BRIGHT/full level, fg=F (bit3=1) is the DIM.
// (An intermediate note had this inverted, which made skin glow brighter than the room.)
//   off=0x00 (0.00)   dim=0x0F (~0.50, fg=F bit3=1)   full=0x07 (1.00, fg=7 bit3=0)
static const int ShadeLevel[3]    = {0, 128, 255};   // 0.00, 0.50, 1.00 * 255
static const uint8_t ShadeAttr[3] = {0x00, 0x0F, 0x07};  // off, dim(0x0F), full(0x07)

// Nearest of all 3 levels (incl off) -- for flat-cell / mean decisions.
static int NearestLevel(const int v)
{
	int best = 0, bestd = 1 << 30;
	for (int k = 0; k < 3; ++k) {
		const int d = v > ShadeLevel[k] ? v - ShadeLevel[k] : ShadeLevel[k] - v;
		if (d < bestd) { bestd = d; best = k; }
	}
	return best;
}

// Nearest NON-OFF level (dim=1 or full=2) -- the single ink for a cell's lit pixels.
static int NearestInk(const int v)
{
	return (v - ShadeLevel[1] < ShadeLevel[2] - v) ? 1 : 2;
}

ShadedPage PackShaded(const Grayscale& gray, const int var_thresh)
{
	ShadedPage out = {};

	for (int cy = 0; cy < PageRows; ++cy) {
		for (int cx = 0; cx < PageCols; ++cx) {
			// Gather the cell's 8 sub-pixels (i = row*2 + col = box bit order).
			int sub[8] = {};
			int sum    = 0;
			int lo = 255, hi = 0;
			for (int row = 0; row < 4; ++row) {
				for (int col = 0; col < 2; ++col) {
					const int v = gray[(cy * 4 + row) * ImageWidth +
					                   (cx * 2 + col)];
					sub[row * 2 + col] = v;
					sum += v;
					lo = v < lo ? v : lo;
					hi = v > hi ? v : hi;
				}
			}
			const int mean = sum / 8;

			// Box pattern = pixels >= mean (the lit/foreground group). bg is BLACK.
			int fg_sum = 0, fg_n = 0;
			uint8_t ch = 0;
			for (int i = 0; i < 8; ++i) {
				if (sub[i] >= mean) {
					ch |= static_cast<uint8_t>(1 << i);
					fg_sum += sub[i];
					++fg_n;
				}
			}
			// Single ink level for the lit pixels (dim or full).
			int lvl = NearestInk(fg_n ? fg_sum / fg_n : mean);

			// Flat cell -> solid fill at nearest of all 3 levels (incl off).
			if (hi - lo < var_thresh) {
				const int ml = NearestLevel(mean);
				ch  = ml ? 0xFF : 0x00;
				lvl = ml;
			} else if (ch == 0) {
				lvl = 0;  // detail cell with no lit pixels -> off (no stray ink)
			}

			const int cell    = cy * PageCols + cx;
			out[cell * 2]     = ch;
			out[cell * 2 + 1] = ShadeAttr[lvl];   // always {0x00,0x0F,0x07}: no bit 7
		}
	}

	return out;
}

} // namespace BoxStream
