// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

#ifndef DOSBOX_BOXAUDIO_BOX_AUDIO_H
#define DOSBOX_BOXAUDIO_BOX_AUDIO_H

#include "config/config.h"

// boxaudio: the *audio* sender half of the Compaq Portable III streaming
// pipeline, the companion to boxstream's video. It taps the mixer's
// fully-mixed master output (every source: Sound Blaster, OPL/AdLib, PC
// speaker, GUS, CD audio, Covox - already mixed and resampled), converts it to
// a compact PCM wire format and streams it over TCP to any connected client.
//
// Because the tap is the master mix (not Sound Blaster register/DMA
// interception) it is source-agnostic: it works for any program that makes any
// sound, not just SB titles.

void BOXAUDIO_AddConfigSection(const ConfigPtr& conf);
void BOXAUDIO_Init();
void BOXAUDIO_Destroy();
bool BOXAUDIO_IsEnabled();

// Called from the mixer thread with the fully-mixed master output as
// interleaved left/right float samples in int16 range (+/-32768), produced at
// source_rate_hz. The call is cheap and never blocks the mixer thread; it
// returns immediately when streaming is disabled or no client is connected.
void BOXAUDIO_SubmitMaster(const float* interleaved_lr, int num_frames,
                           int source_rate_hz);

#endif // DOSBOX_BOXAUDIO_BOX_AUDIO_H
