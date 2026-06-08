// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

// Native encoder microbenchmark (NOT part of the DOSBox build).
//
// Measures the per-frame cost of the format-specific work the streaming card
// does on every presented frame: Floyd-Steinberg dither (160x100) + box pack
// (2000 bytes). This is the source-resolution-independent core; the upstream
// area-average downsample scales with source pixels and is benchmarked
// separately in the Python harness via real end-to-end FPS.
//
// Build: clang++ -std=c++2b -O3 ../box_encode.cpp bench_encode.cpp -o bench

#include "../box_encode.h"

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>

using namespace BoxStream;
using Clock = std::chrono::steady_clock;

// A moving gradient so every iteration dithers different data (defeats both
// the optimiser and any pathological all-same-input timing).
static Grayscale MakeGradient(const int phase)
{
	Grayscale g = {};
	for (int y = 0; y < ImageHeight; ++y) {
		for (int x = 0; x < ImageWidth; ++x) {
			g[y * ImageWidth + x] = static_cast<uint8_t>(
			        (x * 13 + y * 7 + phase * 3) & 0xff);
		}
	}
	return g;
}

int main(int argc, char** argv)
{
	const int iterations = (argc > 1) ? std::atoi(argv[1]) : 200000;

	// Warmup + checksum sink so nothing is optimised away.
	uint64_t sink = 0;

	const auto t0 = Clock::now();
	for (int i = 0; i < iterations; ++i) {
		const auto gray  = MakeGradient(i);
		const auto mono  = FloydSteinbergDither(gray);
		const auto frame = PackBoxes(mono);
		sink += frame[(i * 7) % FrameBytes];
	}
	const auto t1 = Clock::now();

	const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
	                        t1 - t0)
	                        .count();
	const double ns_per_frame = static_cast<double>(ns) / iterations;
	const double fps          = 1e9 / ns_per_frame;

	std::printf("iterations      %d\n", iterations);
	std::printf("ns/frame        %.0f\n", ns_per_frame);
	std::printf("us/frame        %.2f\n", ns_per_frame / 1000.0);
	std::printf("max encode fps  %.0f\n", fps);
	std::printf("checksum        %llu\n",
	            static_cast<unsigned long long>(sink));
	return 0;
}
