// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

// Standalone parity harness (NOT part of the DOSBox build).
//
// Reads 16000 bytes of 160x100 grayscale from argv[1], runs the exact
// production encode pipeline (FloydSteinbergDither -> PackBoxes), and writes
// the 2000-byte box page to argv[2]. verify_encode.py compares the result
// against boxlib (the single source of truth).
//
// Build: clang++ -std=c++23 box_encode.cpp box_encode_verify.cpp -o verify

#include "box_encode.h"

#include <cstdio>

int main(int argc, char** argv)
{
	if (argc != 3) {
		std::fprintf(stderr, "usage: %s gray.bin frame.bin\n", argv[0]);
		return 2;
	}

	BoxStream::Grayscale gray = {};

	FILE* in = std::fopen(argv[1], "rb");
	if (!in) {
		std::fprintf(stderr, "cannot open %s\n", argv[1]);
		return 2;
	}
	const auto got = std::fread(gray.data(), 1, gray.size(), in);
	std::fclose(in);
	if (got != gray.size()) {
		std::fprintf(stderr, "expected %zu gray bytes, got %zu\n",
		             gray.size(), got);
		return 2;
	}

	const auto mono  = BoxStream::FloydSteinbergDither(gray);
	const auto frame = BoxStream::PackBoxes(mono);

	FILE* out = std::fopen(argv[2], "wb");
	if (!out) {
		std::fprintf(stderr, "cannot open %s\n", argv[2]);
		return 2;
	}
	std::fwrite(frame.data(), 1, frame.size(), out);
	std::fclose(out);

	return 0;
}
