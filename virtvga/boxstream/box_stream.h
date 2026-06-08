// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

#ifndef DOSBOX_BOXSTREAM_BOX_STREAM_H
#define DOSBOX_BOXSTREAM_BOX_STREAM_H

#include <cstdint>

#include "config/config.h"

struct RenderedImage;

// Box-pixel streaming "graphics card".
//
// When the emulated video card presents a frame in a graphics mode, the render
// thread hands that frame to SubmitFrame (a cheap copy). A native worker thread
// then downsamples it to 160x100, Floyd-Steinberg dithers it, packs it into a
// 2000-byte box page (see box_encode.h), and broadcasts it over TCP to every
// connected client with minimal latency (Nagle disabled, latest-frame-wins).
//
// The worker runs independently of the emulated CPU and the host present rate,
// so throttling the DOS machine never throttles the stream.

void BOXSTREAM_AddConfigSection(const ConfigPtr& conf);
void BOXSTREAM_Init();
void BOXSTREAM_Destroy();

bool BOXSTREAM_IsEnabled();

// Called from the render thread when a graphics-mode frame is presented.
// No-op (and cheap to call) when streaming is disabled. Copies the frame into
// a single latest-wins slot and wakes the worker; never blocks on the network.
void BOXSTREAM_SubmitFrame(const RenderedImage& image);

// Called from the render thread when a TEXT-mode frame is presented. Reads the
// guest's 80x25 char+attr cells (4000 bytes, char,attr,char,attr,...) from the
// emulated B800 text page and copies them into the same latest-wins slot, but
// tagged as a TEXT frame. The worker emits a typed 'T' frame. This is the path
// that carries the real characters (colours/box-drawing) -- text is NOT
// downsampled.
void BOXSTREAM_SubmitText(const uint8_t* char_attr, int bytes);

#endif // DOSBOX_BOXSTREAM_BOX_STREAM_H
