// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

#ifndef DOSBOX_BOXKEYS_BOX_KEYS_H
#define DOSBOX_BOXKEYS_BOX_KEYS_H

#include "config/config.h"

// boxkeys: the keyboard *receiver* half of the Compaq Portable III streaming
// pipeline, the reverse direction of boxstream (video) and boxaudio (audio).
// While those two SEND the emulated machine's display and sound to a remote
// client, boxkeys RECEIVES keystrokes from that client and injects them into
// the emulated keyboard, so a remote viewer can actually steer the running
// program (e.g. play DOOM: arrows, Ctrl=fire, Alt=strafe, Space, Esc, Enter).
//
// Threading: the TCP worker thread only PARSES wire events and pushes them onto
// a mutex-protected queue. KEYBOARD_AddKey() must run on the emulation thread
// (same thread that the SDL/mapper key path and the keyboard's own typematic
// PIC events use), so a recurring PIC_AddEvent timer DRAINS the queue on the
// emulation thread and does the actual injection. The worker never touches the
// emulated keyboard directly.
//
// --- Wire protocol (BXK1) ---------------------------------------------------
//
// Client connects; server immediately sends a 4-byte magic 'BXK1' so the client
// can confirm it reached a boxkeys server. The client then sends a stream of
// fixed 2-byte key events, forever:
//
//   byte 0: key code  -- the DOSBox KBD_KEYS enum value (see input/keyboard.h).
//                        Using the enum value directly means zero ambiguity; the
//                        Python sender ships the same name->code table.
//   byte 1: flags     -- bit0 = is_pressed (1 = make/key-down, 0 = break/key-up)
//                        other bits reserved, must be 0.
//
// Make/break is explicit: the sender must send a make AND a later break for
// every key (DOOM needs held keys). A bare terminal can't observe key-up, so
// the Python sender synthesises a break a short, fixed hold after each make -
// a real constraint, documented honestly, not a silent fudge.

void BOXKEYS_AddConfigSection(const ConfigPtr& conf);
void BOXKEYS_Init();
void BOXKEYS_Destroy();
bool BOXKEYS_IsEnabled();

#endif // DOSBOX_BOXKEYS_BOX_KEYS_H
