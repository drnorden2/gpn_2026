// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

#include "box_audio.h"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>

#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cstring>

#include "config/config.h"
#include "dosbox.h"
#include "hardware/serialport/misc_util.h"
#include "misc/logging.h"
#include "utils/math_utils.h"

namespace BoxAudio {

using namespace std::chrono_literals;

// --- Wire format ------------------------------------------------------------
//
// On connect the server sends one fixed 12-byte header (little-endian), then a
// continuous raw PCM byte stream in the announced format, forever. The format
// deliberately matches Sound Blaster conventions so the DOS receiver can feed
// the bytes straight to SB DMA with no conversion:
//   - 8-bit  is UNSIGNED (0x80 = silence), as SB 8-bit DMA expects.
//   - 16-bit is SIGNED little-endian, as SB16 16-bit DMA expects.
//   - stereo is interleaved L,R.

constexpr uint8_t WireMagic[4] = {'B', 'X', 'A', '1'};

struct WireHeader {
	uint8_t magic[4]      = {WireMagic[0], WireMagic[1], WireMagic[2], WireMagic[3]};
	uint8_t rate_lo       = 0; // sample_rate_hz, 32-bit LE
	uint8_t rate_ml       = 0;
	uint8_t rate_mh       = 0;
	uint8_t rate_hi       = 0;
	uint8_t bits          = 0; // 8 or 16
	uint8_t channels      = 0; // 1 or 2
	uint8_t reserved[2]   = {0, 0};
};
static_assert(sizeof(WireHeader) == 12);

// --- Configuration (resolved once at Init) ----------------------------------

static bool is_enabled       = false;
static uint16_t server_port  = 6401;
static uint16_t udp_port     = 0;     // 0 = UDP audio off
static int wire_rate_hz      = 11025;
static int wire_bits         = 8;
static bool wire_stereo      = false;

// --- BXAU: UDP audio transport (loss-tolerant, for the marginal-WiFi 286) ----
// Like the video leg: no TCP flow control, so a slow/lossy link can't back up
// the host FIFO (the "consumer behind, dropped" stall) or freeze the client into
// replaying its DMA buffer. PCM goes out in small datagrams; a lost one is just a
// brief gap the client fills with silence. Each datagram = a 4-byte running byte
// offset (LE) into the PCM stream + up to BoxAuChunk PCM bytes. Clients subscribe
// with a 4-byte "BXAU" keepalive ~1x/sec; the host streams to every endpoint seen
// in the last BoxAuTimeoutMs. Constants MUST match the DOS client (mtcp_api.cpp).
constexpr int  BoxAuHdr        = 4;
constexpr int  BoxAuChunk      = 512;       // 64 ms @ 8000 -- fine loss granularity
constexpr char BoxAuHello[4]   = {'B', 'X', 'A', 'U'};
constexpr int  BoxAuTimeoutMs  = 5000;

// Bytes the receiver consumes per second; used to bound the FIFO so a stalled
// or absent client can never make latency (or memory) grow without limit.
static int wire_bytes_per_sec()
{
	return wire_rate_hz * (wire_bits / 8) * (wire_stereo ? 2 : 1);
}

// --- Producer-side conversion state (mixer thread only) ---------------------
//
// The mixer thread owns all conversion state, so no locking is needed for the
// resampler/filter. The producer does the cheap work (downmix -> one-pole
// anti-alias -> linear resample -> requantize) and pushes finished wire bytes
// into the FIFO; the worker thread only moves bytes to the network.

static int src_rate_hz       = 0;     // last seen mixer rate
static double src_per_dst    = 0.0;   // source samples per wire sample
static double resample_phase = 0.0;   // fractional position of next wire sample
static float prev_l          = 0.0f;  // last filtered source sample (left/mono)
static float prev_r          = 0.0f;
static float lpf_l           = 0.0f;  // one-pole low-pass memory
static float lpf_r           = 0.0f;
static float lpf_alpha       = 1.0f;

static void ConfigureResampler(const int source_rate_hz)
{
	src_rate_hz    = source_rate_hz;
	src_per_dst    = static_cast<double>(source_rate_hz) / wire_rate_hz;
	resample_phase = 0.0;
	prev_l = prev_r = 0.0f;
	lpf_l = lpf_r = 0.0f;

	// One-pole low-pass just below the wire Nyquist to tame the worst
	// downsampling aliasing. Cheap (one multiply-add per sample); this is a
	// deliberately low-cost filter for a deliberately low-fi stream.
	const double cutoff_hz = std::min(wire_rate_hz * 0.45, source_rate_hz * 0.45);
	const double rc        = 1.0 / (2.0 * M_PI * cutoff_hz);
	const double dt        = 1.0 / source_rate_hz;
	lpf_alpha              = static_cast<float>(dt / (rc + dt));
}

static inline uint8_t ToU8(const float s)
{
	const int v = clamp_to_int16(static_cast<int>(s));
	return static_cast<uint8_t>((v >> 8) + 128);
}

// --- FIFO shared between mixer thread (producer) and worker (consumer) -------

static std::mutex fifo_mutex            = {};
static std::condition_variable fifo_cv  = {};
static std::vector<uint8_t> fifo        = {};
static bool stop_worker                 = false;

// Set by the worker when at least one client is connected. The producer skips
// all conversion work when nobody is listening.
static std::atomic<bool> has_clients = false;

static std::thread worker_thread = {};
static bool worker_running       = false;

static void PushWireSample(const float left, const float right)
{
	// Caller holds fifo_mutex.
	if (wire_bits == 16) {
		const int16_t l = static_cast<int16_t>(
		        clamp_to_int16(static_cast<int>(left)));
		fifo.push_back(static_cast<uint8_t>(l & 0xff));
		fifo.push_back(static_cast<uint8_t>((l >> 8) & 0xff));
		if (wire_stereo) {
			const int16_t r = static_cast<int16_t>(
			        clamp_to_int16(static_cast<int>(right)));
			fifo.push_back(static_cast<uint8_t>(r & 0xff));
			fifo.push_back(static_cast<uint8_t>((r >> 8) & 0xff));
		}
	} else {
		fifo.push_back(ToU8(left));
		if (wire_stereo) {
			fifo.push_back(ToU8(right));
		}
	}
}

static void Broadcast(std::vector<std::unique_ptr<NETClientSocket>>& clients,
                      const uint8_t* data, const size_t len)
{
	for (auto it = clients.begin(); it != clients.end();) {
		auto& client = *it;
		if (!client->isopen || !client->SendArray(data, len)) {
			char addr[128] = {};
			it = clients.erase(it);
			LOG_INFO("BOXAUDIO: Client disconnected%s", addr);
		} else {
			++it;
		}
	}
}

static void SendHeader(NETClientSocket& client)
{
	WireHeader h     = {};
	const auto rate  = static_cast<uint32_t>(wire_rate_hz);
	h.rate_lo        = static_cast<uint8_t>(rate & 0xff);
	h.rate_ml        = static_cast<uint8_t>((rate >> 8) & 0xff);
	h.rate_mh        = static_cast<uint8_t>((rate >> 16) & 0xff);
	h.rate_hi        = static_cast<uint8_t>((rate >> 24) & 0xff);
	h.bits           = static_cast<uint8_t>(wire_bits);
	h.channels       = static_cast<uint8_t>(wire_stereo ? 2 : 1);

	client.SendArray(reinterpret_cast<const uint8_t*>(&h), sizeof(h));
}

// --- UDP audio transport (BXAU) -------------------------------------------
struct UdpEndpoint {
	uint32_t ip   = 0;
	uint16_t port = 0;
	int64_t  seen = 0;
};

static int64_t NowMs()
{
	return std::chrono::duration_cast<std::chrono::milliseconds>(
	               std::chrono::steady_clock::now().time_since_epoch())
	        .count();
}

static int UdpOpen(const uint16_t port)
{
	int fd = socket(AF_INET, SOCK_DGRAM, 0);
	if (fd < 0) {
		return -1;
	}
	int yes = 1;
	setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
	fcntl(fd, F_SETFL, O_NONBLOCK);
	sockaddr_in a     = {};
	a.sin_family      = AF_INET;
	a.sin_addr.s_addr = htonl(INADDR_ANY);
	a.sin_port        = htons(port);
	if (bind(fd, reinterpret_cast<sockaddr*>(&a), sizeof(a)) < 0) {
		close(fd);
		return -1;
	}
	return fd;
}

static void UdpServiceSubscribers(const int fd, std::vector<UdpEndpoint>& eps)
{
	uint8_t buf[64];
	for (;;) {
		sockaddr_in src = {};
		socklen_t slen  = sizeof(src);
		const auto n    = recvfrom(fd, buf, sizeof(buf), 0,
		                           reinterpret_cast<sockaddr*>(&src), &slen);
		if (n <= 0) {
			break;
		}
		bool found = false;
		for (auto& e : eps) {
			if (e.ip == src.sin_addr.s_addr && e.port == src.sin_port) {
				e.seen = NowMs();
				found  = true;
				break;
			}
		}
		if (!found) {
			char a[INET_ADDRSTRLEN] = {};
			inet_ntop(AF_INET, &src.sin_addr, a, sizeof(a));
			LOG_INFO("BOXAUDIO: UDP client subscribed from %s:%u", a,
			         ntohs(src.sin_port));
			eps.push_back({src.sin_addr.s_addr, src.sin_port, NowMs()});
		}
	}
	const int64_t cutoff = NowMs() - BoxAuTimeoutMs;
	eps.erase(std::remove_if(eps.begin(), eps.end(),
	                         [cutoff](const UdpEndpoint& e) {
		                         return e.seen < cutoff;
	                         }),
	          eps.end());
}

// Send a block of PCM to every subscriber, split into BoxAuChunk datagrams each
// tagged with its running byte offset (so the client silence-fills lost ones).
static void BroadcastAudioUdp(const int fd, std::vector<UdpEndpoint>& eps,
                              const uint8_t* data, const size_t len, uint32_t& seq)
{
	uint8_t dg[BoxAuHdr + BoxAuChunk];
	size_t off = 0;
	while (off < len) {
		const size_t chunk = std::min(static_cast<size_t>(BoxAuChunk), len - off);
		dg[0] = static_cast<uint8_t>(seq & 0xFF);
		dg[1] = static_cast<uint8_t>((seq >> 8) & 0xFF);
		dg[2] = static_cast<uint8_t>((seq >> 16) & 0xFF);
		dg[3] = static_cast<uint8_t>((seq >> 24) & 0xFF);
		memcpy(dg + BoxAuHdr, data + off, chunk);
		const size_t dlen = BoxAuHdr + chunk;
		for (auto& e : eps) {
			sockaddr_in a     = {};
			a.sin_family      = AF_INET;
			a.sin_addr.s_addr = e.ip;
			a.sin_port        = e.port;
			sendto(fd, dg, dlen, 0, reinterpret_cast<sockaddr*>(&a), sizeof(a));
		}
		seq += static_cast<uint32_t>(chunk);
		off += chunk;
	}
}

static void Run(const uint16_t port, const uint16_t aud_udp_port)
{
	auto server = std::make_unique<TCPServerSocket>(port);
	if (!server->isopen) {
		LOG_WARNING("BOXAUDIO: Failed to bind TCP port %u", port);
		return;
	}
	LOG_INFO("BOXAUDIO: Serving %d Hz %d-bit %s PCM on TCP port %u",
	         wire_rate_hz, wire_bits, wire_stereo ? "stereo" : "mono", port);

	int udp_fd = -1;
	if (aud_udp_port != 0) {
		udp_fd = UdpOpen(aud_udp_port);
		if (udp_fd < 0) {
			LOG_WARNING("BOXAUDIO: Failed to bind UDP port %u", aud_udp_port);
		} else {
			LOG_INFO("BOXAUDIO: UDP audio transport on port %u", aud_udp_port);
		}
	}
	std::vector<UdpEndpoint> udp_eps = {};
	uint32_t udp_seq                 = 0;

	std::vector<std::unique_ptr<NETClientSocket>> clients = {};
	std::vector<uint8_t> outgoing                         = {};

	for (;;) {
		{
			std::unique_lock lock(fifo_mutex);
			fifo_cv.wait_for(lock, 50ms, [] {
				return !fifo.empty() || stop_worker;
			});
			if (stop_worker) {
				break;
			}
			outgoing.swap(fifo);
			fifo.clear();
		}

		while (auto* c = server->Accept()) {
			char addr[128] = {};
			c->GetRemoteAddressString(addr);
			LOG_INFO("BOXAUDIO: Client connected from %s", addr);
			SendHeader(*c);
			clients.emplace_back(c);
		}

		if (udp_fd >= 0) {
			UdpServiceSubscribers(udp_fd, udp_eps);
		}

		// Produce audio if ANYONE is listening (TCP client or UDP subscriber).
		has_clients.store(!clients.empty() || !udp_eps.empty(),
		                  std::memory_order_relaxed);

		if (!outgoing.empty()) {
			if (!clients.empty()) {
				Broadcast(clients, outgoing.data(), outgoing.size());
			}
			if (udp_fd >= 0 && !udp_eps.empty()) {
				BroadcastAudioUdp(udp_fd, udp_eps, outgoing.data(),
				                  outgoing.size(), udp_seq);
			}
			has_clients.store(!clients.empty() || !udp_eps.empty(),
			                  std::memory_order_relaxed);
		}
		outgoing.clear();
	}

	if (udp_fd >= 0) {
		close(udp_fd);
	}
}

static void InitConfigSettings(SectionProp& section)
{
	using enum Property::Changeable::Value;

	auto enabled = section.AddBool("boxaudio_enabled", OnlyAtStart, false);
	enabled->SetHelp(
	        "Stream the fully-mixed audio output as raw PCM over TCP (disabled by\n"
	        "default). Every sound source (Sound Blaster, AdLib/OPL, PC speaker, GUS,\n"
	        "CD audio, Covox) is captured from the master mix, so this is not specific\n"
	        "to any one sound card. On connect the server sends a 12-byte header\n"
	        "(magic 'BXA1', sample rate, bits, channels) then a continuous PCM stream.\n"
	        "\n"
	        "Note: the server listens on all network interfaces so any client on your\n"
	        "network can connect.");

	auto port = section.AddInt("boxaudio_port", OnlyAtStart, 6401);
	port->SetMinMax(1, 0xFFFF);
	port->SetHelp("TCP port the audio stream server listens on.");

	auto uport = section.AddInt("boxaudio_udp_port", OnlyAtStart, 0);
	uport->SetMinMax(0, 0xFFFF);
	uport->SetHelp(
	        "Also stream the SAME PCM over UDP on this port (0 = off, default).\n"
	        "UDP audio is the loss-tolerant transport for a marginal link (the 286\n"
	        "over WiFi): no TCP flow control, so a slow/lossy link can't back up the\n"
	        "host FIFO or freeze the client into replaying its DMA buffer -- a lost\n"
	        "datagram is just a brief gap the client fills with silence. The TCP port\n"
	        "above keeps working in parallel. Client subscribes with a 'BXAU'\n"
	        "keepalive ~1x/sec.");

	auto rate = section.AddInt("boxaudio_rate_hz", OnlyAtStart, 11025);
	rate->SetMinMax(4000, 48000);
	rate->SetHelp(
	        "Sample rate of the streamed PCM in Hz (default 11025 - the lowest tier\n"
	        "that stays intelligible while keeping the 286 receiver and the network\n"
	        "link comfortable). The master mix is resampled to this rate.");

	auto bits = section.AddInt("boxaudio_bits", OnlyAtStart, 8);
	bits->SetMinMax(8, 16);
	bits->SetHelp(
	        "Bit depth of the streamed PCM: 8 (unsigned, Sound Blaster-style) or 16\n"
	        "(signed little-endian). Any value other than 16 is treated as 8.");

	auto stereo = section.AddBool("boxaudio_stereo", OnlyAtStart, false);
	stereo->SetHelp(
	        "Stream stereo (interleaved L,R) instead of mono (default mono - half the\n"
	        "bytes and what the single-speaker Compaq target plays back).");
}

} // namespace BoxAudio

void BOXAUDIO_SubmitMaster(const float* interleaved_lr, const int num_frames,
                           const int source_rate_hz)
{
	using namespace BoxAudio;

	if (!is_enabled || !has_clients.load(std::memory_order_relaxed)) {
		return;
	}
	if (num_frames <= 0 || source_rate_hz <= 0) {
		return;
	}

	if (source_rate_hz != src_rate_hz) {
		ConfigureResampler(source_rate_hz);
	}

	std::lock_guard lock(fifo_mutex);

	for (int i = 0; i < num_frames; ++i) {
		float l = interleaved_lr[i * 2];
		float r = interleaved_lr[i * 2 + 1];

		if (!wire_stereo) {
			l = r = (l + r) * 0.5f;
		}

		// One-pole anti-alias low-pass before downsampling.
		lpf_l += lpf_alpha * (l - lpf_l);
		lpf_r += lpf_alpha * (r - lpf_r);

		// Linear-interpolate output samples that fall between the
		// previous and current (filtered) source samples.
		while (resample_phase < 1.0) {
			const auto t = static_cast<float>(resample_phase);
			PushWireSample(prev_l + (lpf_l - prev_l) * t,
			               prev_r + (lpf_r - prev_r) * t);
			resample_phase += src_per_dst;
		}
		resample_phase -= 1.0;
		prev_l = lpf_l;
		prev_r = lpf_r;
	}

	// Bound the backlog to ~1 second; if the consumer can't keep up, drop
	// the OLDEST audio (a forward skip) rather than grow latency forever.
	// This mirrors the mixer's own capture-queue overflow policy.
	const size_t cap = static_cast<size_t>(wire_bytes_per_sec());
	if (fifo.size() > cap) {
		const size_t drop = fifo.size() - cap;
		fifo.erase(fifo.begin(), fifo.begin() + drop);
		LOG_WARNING("BOXAUDIO: consumer behind, dropped %zu bytes", drop);
	}

	fifo_cv.notify_one();
}

bool BOXAUDIO_IsEnabled()
{
	return BoxAudio::is_enabled;
}

void BOXAUDIO_Init()
{
	using namespace BoxAudio;

	auto section = get_section("boxaudio");
	if (!section->GetBool("boxaudio_enabled")) {
		return;
	}

	server_port = check_cast<uint16_t>(section->GetInt("boxaudio_port"));
	udp_port    = check_cast<uint16_t>(section->GetInt("boxaudio_udp_port"));
	wire_rate_hz = section->GetInt("boxaudio_rate_hz");
	wire_bits    = (section->GetInt("boxaudio_bits") == 16) ? 16 : 8;
	wire_stereo  = section->GetBool("boxaudio_stereo");

	src_rate_hz       = 0; // force resampler (re)config on first frame
	stop_worker       = false;
	has_clients.store(false, std::memory_order_relaxed);
	worker_thread  = std::thread(Run, server_port, udp_port);
	worker_running = true;
	is_enabled     = true;
}

void BOXAUDIO_Destroy()
{
	using namespace BoxAudio;

	if (!worker_running) {
		return;
	}
	{
		std::lock_guard lock(fifo_mutex);
		stop_worker = true;
	}
	fifo_cv.notify_one();
	worker_thread.join();

	worker_running = false;
	is_enabled     = false;
	has_clients.store(false, std::memory_order_relaxed);
}

void BOXAUDIO_AddConfigSection(const ConfigPtr& conf)
{
	assert(conf);

	auto section = conf->AddSection("boxaudio");
	BoxAudio::InitConfigSettings(*section);
}
