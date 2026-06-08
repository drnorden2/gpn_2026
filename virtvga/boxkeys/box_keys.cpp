// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

#include "box_keys.h"

#include <atomic>
#include <cstdint>
#include <memory>
#include <mutex>
#include <queue>
#include <thread>
#include <vector>

#include "config/config.h"
#include "dosbox.h"
#include "hardware/input/keyboard.h"
#include "hardware/pic.h"
#include "hardware/serialport/misc_util.h"
#include "misc/logging.h"
#include "utils/checks.h"

CHECK_NARROWING();

namespace BoxKeys {

using namespace std::chrono_literals;

// --- Wire format ------------------------------------------------------------
//
// On connect the server sends a 4-byte magic, then reads a stream of 2-byte key
// events (key code = KBD_KEYS enum value, flags bit0 = is_pressed). See the
// header for the full protocol description.

constexpr uint8_t WireMagic[4] = {'B', 'X', 'K', '1'};
constexpr size_t EventSize     = 2;
constexpr uint8_t FlagPressed  = 0x01;

// How often the emulation-thread drain runs (ms of emulated time). Fine-grained
// enough that held keys feel responsive, coarse enough to be negligible.
constexpr double DrainPeriodMs = 5.0;

// --- Configuration (resolved once at Init) ----------------------------------

static bool is_enabled      = false;
static uint16_t server_port = 6402;

// --- Event queue: worker thread (producer) -> emulation thread (consumer) ---
//
// The worker thread parses wire bytes into (key, is_pressed) events and pushes
// them here. A recurring PIC event drains them on the emulation thread, which
// is the ONLY thread allowed to call KEYBOARD_AddKey.

struct KeyEvent {
	KBD_KEYS key       = KBD_NONE;
	bool is_pressed    = false;
};

static std::mutex queue_mutex     = {};
static std::queue<KeyEvent> queue = {};

static std::atomic<bool> stop_worker = false;
static std::thread worker_thread     = {};
static bool worker_running           = false;
static std::atomic<bool> drain_active = false;

static void PushEvent(const KeyEvent& ev)
{
	std::lock_guard lock(queue_mutex);
	// Bound the queue so a flood (or an emulation pause) can't grow memory
	// without limit. A few hundred pending keystrokes is already absurd;
	// drop the OLDEST so the newest intent still lands.
	constexpr size_t cap = 256;
	while (queue.size() >= cap) {
		queue.pop();
	}
	queue.push(ev);
}

// --- Emulation-thread drain (PIC event) -------------------------------------
//
// Runs on the emulation thread. Injects every pending event via KEYBOARD_AddKey
// and reschedules itself. Self-perpetuating while the module is active.

static void DrainEvents(uint32_t /*val*/)
{
	if (!drain_active.load(std::memory_order_relaxed)) {
		return;
	}

	for (;;) {
		KeyEvent ev = {};
		{
			std::lock_guard lock(queue_mutex);
			if (queue.empty()) {
				break;
			}
			ev = queue.front();
			queue.pop();
		}
		if (ev.key > KBD_NONE && ev.key < KBD_LAST) {
			KEYBOARD_AddKey(ev.key, ev.is_pressed);
		}
	}

	PIC_AddEvent(DrainEvents, DrainPeriodMs);
}

// --- Worker thread: TCP accept + parse --------------------------------------

static void HandleClientBytes(const uint8_t* data, const size_t len,
                              std::vector<uint8_t>& partial)
{
	partial.insert(partial.end(), data, data + len);

	size_t off = 0;
	while (partial.size() - off >= EventSize) {
		const uint8_t code  = partial[off];
		const uint8_t flags = partial[off + 1];
		off += EventSize;

		KeyEvent ev   = {};
		ev.key        = static_cast<KBD_KEYS>(code);
		ev.is_pressed = (flags & FlagPressed) != 0;
		LOG_INFO("BOXKEYS: rx code=%u flags=%u -> key=%d pressed=%d", code,
		         flags, static_cast<int>(ev.key), ev.is_pressed ? 1 : 0);
		PushEvent(ev);
	}

	if (off > 0) {
		partial.erase(partial.begin(), partial.begin() + static_cast<long>(off));
	}
}

static void Run(const uint16_t port)
{
	auto server = std::make_unique<TCPServerSocket>(port);
	if (!server->isopen) {
		LOG_WARNING("BOXKEYS: Failed to bind TCP port %u", port);
		return;
	}
	LOG_INFO("BOXKEYS: Listening for remote keystrokes on TCP port %u", port);

	std::unique_ptr<NETClientSocket> client = {};
	std::vector<uint8_t> partial            = {};
	uint8_t buf[256]                        = {};

	while (!stop_worker.load(std::memory_order_relaxed)) {
		// Poll for a new connection EVERY iteration, even while a client is
		// already attached: a TCP receiver cannot reliably detect a peer's
		// clean half-close while idle (asio's available() returns 0 with no
		// error for both "idle" and "closed"), so we must never let one client
		// block the accept path. A fresh connection simply REPLACES the old one
		// (latest-wins) and is re-greeted -- this is what lets a remote client
		// reconnect after it (or its host) drops, instead of wedging the server.
		if (auto* raw = server->Accept()) {
			client.reset(raw);
			partial.clear();
			char addr[128] = {};
			client->GetRemoteAddressString(addr);
			LOG_INFO("BOXKEYS: Key client connected from %s", addr);
			client->SendArray(WireMagic, sizeof(WireMagic));
		}

		if (!client) {
			std::this_thread::sleep_for(20ms);
			continue;
		}

		size_t n = sizeof(buf);
		if (!client->ReceiveArray(buf, n)) {
			LOG_INFO("BOXKEYS: Key client disconnected");
			client.reset();
			partial.clear();
			continue;
		}
		if (n > 0) {
			HandleClientBytes(buf, n, partial);
		} else {
			std::this_thread::sleep_for(2ms);
		}
	}
}

static void InitConfigSettings(SectionProp& section)
{
	using enum Property::Changeable::Value;

	auto enabled = section.AddBool("boxkeys_enabled", OnlyAtStart, false);
	enabled->SetHelp(
	        "Receive keystrokes from a remote client over TCP and inject them into\n"
	        "the emulated keyboard (disabled by default). This is the reverse of the\n"
	        "boxstream/boxaudio senders: it lets a remote viewer steer the running\n"
	        "program. On connect the server sends a 4-byte magic 'BXK1', then reads a\n"
	        "stream of 2-byte key events (KBD_KEYS code, flags bit0 = pressed).\n"
	        "\n"
	        "Note: the server listens on all network interfaces, so any client on your\n"
	        "network can send keystrokes to this machine.");

	auto port = section.AddInt("boxkeys_port", OnlyAtStart, 6402);
	port->SetMinMax(1, 0xFFFF);
	port->SetHelp("TCP port the keyboard-injection server listens on.");
}

} // namespace BoxKeys

bool BOXKEYS_IsEnabled()
{
	return BoxKeys::is_enabled;
}

void BOXKEYS_Init()
{
	using namespace BoxKeys;

	auto section = get_section("boxkeys");
	if (!section->GetBool("boxkeys_enabled")) {
		return;
	}

	server_port = check_cast<uint16_t>(section->GetInt("boxkeys_port"));

	stop_worker.store(false, std::memory_order_relaxed);
	drain_active.store(true, std::memory_order_relaxed);

	// Start the emulation-thread drain timer (this Init runs on the
	// emulation thread, so scheduling the first PIC event is safe here).
	PIC_AddEvent(DrainEvents, DrainPeriodMs);

	worker_thread  = std::thread(Run, server_port);
	worker_running = true;
	is_enabled     = true;
}

void BOXKEYS_Destroy()
{
	using namespace BoxKeys;

	if (!worker_running) {
		return;
	}

	// Stop the emulation-thread drain first (we are on the emulation thread).
	drain_active.store(false, std::memory_order_relaxed);
	PIC_RemoveEvents(DrainEvents);

	stop_worker.store(true, std::memory_order_relaxed);
	worker_thread.join();

	// Flush any events the worker queued but the drain never injected.
	std::lock_guard lock(queue_mutex);
	std::queue<KeyEvent>().swap(queue);

	worker_running = false;
	is_enabled     = false;
}

void BOXKEYS_AddConfigSection(const ConfigPtr& conf)
{
	assert(conf);

	auto section = conf->AddSection("boxkeys");
	BoxKeys::InitConfigSettings(*section);
}
