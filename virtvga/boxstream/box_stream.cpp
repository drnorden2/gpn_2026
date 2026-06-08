// SPDX-FileCopyrightText:  2026-2026 The DOSBox Staging Team
// SPDX-License-Identifier: GPL-2.0-or-later

#include "box_stream.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#include "box_encode.h"
#include "box_proto.h"

#include "config/config.h"
#include "dosbox.h"
#include "hardware/serialport/misc_util.h"
#include "misc/logging.h"
#include "misc/rendered_image.h"
#include "misc/video.h"
#include "utils/rgb888.h"

namespace BoxStream {

using namespace std::chrono_literals;

// A frame snapshot handed over from the render thread. Kept in the source
// pixel format so the (cheap) render-thread copy stays minimal; the worker
// does the per-pixel luminance conversion and downsampling.
struct SourceFrame {
	std::vector<uint8_t> data = {};

	int width  = 0;
	int height = 0;
	int pitch  = 0;

	PixelFormat pixel_format = {};

	std::array<Rgb888, NumVgaColors> palette = {};
};

// Which kind of frame is sitting in the latest-wins slot.
enum class PendingKind { Graphics, Text };

static std::mutex frame_mutex            = {};
static std::condition_variable frame_cv  = {};
static SourceFrame pending_frame         = {};
static std::vector<uint8_t> pending_text = {}; // raw 4000-byte char+attr page
static PendingKind pending_kind          = PendingKind::Graphics;
static bool has_pending_frame            = false;
static bool stop_worker                  = false;

static std::thread worker_thread = {};
static bool worker_running       = false;

static bool is_enabled = false;

// Quality options (set from config at init). Defaults match the convert/ findings'
// recommended profile for live video: linear light + temporally-stable blue noise.
// Edge is the rotoscope/edge-detection render (no dither): the convert/ findings'
// most-legible-for-video path, ported to the live card.
enum class DitherMode { Floyd, Bayer, BlueNoise, Atkinson, Edge };
static DitherMode dither_mode = DitherMode::BlueNoise;
static bool linear_light      = true;
static bool autocontrast_on   = true;

// Edge mode: a box is lit when its source region holds a Sobel gradient at or
// above this percentage of the frame's PEAK gradient (mirrors the convert/ roto
// profile's normalize-by-max then threshold). Lower = more lines.
static int edge_thresh_pct = 10;

// Shaded mode: emit 4000-byte char+attr 'S' frames (per-cell amber half-intensity)
// instead of the 1-bit 2000-byte box page, so the renderer can show actual shades
// (the demo/shade.py + demo/render.py model). Overrides the dither/edge mode.
static bool shaded_mode = false;

// Shaded mid-tone gamma (percent; 100 = off). With only dim/full lit levels, a cell
// goes FULL only when its lit pixels are bright; raw DOOM rarely hits that, so most
// of the image sits at DIM ("full used too little"). A gamma < 1 lifts mid-tones
// toward full while keeping true blacks at OFF (0^g = 0, 255^g = 255). Lower = more
// full/brighter; 100 = linear. Applied to the perceptual gray before block-truncation.
static int shade_gamma_pct = 60;
static int udp_fps         = 0; // 0 = unthrottled; else cap UDP frame rate
static bool clahe_on       = false; // local contrast (CLAHE) before shading
static int clahe_clip_pct  = 300;   // CLAHE clip limit (% of avg bin height)

// sRGB -> linear-light LUT (0..255 -> 0..255). Averaging and dithering in linear
// light is the project's #1 ranked quality win: midtones land at the correct
// brightness instead of washed-out (value 128 ~ 22% light on a 2.2-gamma panel).
static const std::array<uint8_t, 256>& LinearLut()
{
	static const std::array<uint8_t, 256> lut = [] {
		std::array<uint8_t, 256> t{};
		for (int i = 0; i < 256; ++i) {
			const double c = i / 255.0;
			const double l = (c <= 0.04045)
			                         ? c / 12.92
			                         : std::pow((c + 0.055) / 1.055, 2.4);
			t[i] = static_cast<uint8_t>(std::lround(l * 255.0));
		}
		return t;
	}();
	return lut;
}

// Inverse of LinearLut: linear-light (0..255) -> perceptual sRGB (0..255). The
// shaded path averages in linear light (correct) then quantises the per-cell amber
// LEVELS in perceptual space so they match visible brightness -- exactly what
// demo/shade.py.linear_luma does (downsample linear, re-encode to perceptual).
static const std::array<uint8_t, 256>& SrgbEncodeLut()
{
	static const std::array<uint8_t, 256> lut = [] {
		std::array<uint8_t, 256> t{};
		for (int i = 0; i < 256; ++i) {
			const double l = i / 255.0;
			const double c = (l <= 0.0031308)
			                         ? l * 12.92
			                         : 1.055 * std::pow(l, 1.0 / 2.4) - 0.055;
			t[i] = static_cast<uint8_t>(std::lround(c * 255.0));
		}
		return t;
	}();
	return lut;
}

// Rec. 601 luma; integer-only, no gamma (good enough for a 1-bit downsample).
static inline uint8_t Luma(const uint8_t r, const uint8_t g, const uint8_t b)
{
	return static_cast<uint8_t>((r * 77 + g * 150 + b * 29) >> 8);
}

static inline uint8_t Expand5(const uint8_t v)
{
	return static_cast<uint8_t>((v << 3) | (v >> 2));
}

static inline uint8_t Expand6(const uint8_t v)
{
	return static_cast<uint8_t>((v << 2) | (v >> 4));
}

// Luminance of a single source pixel at (x, y).
static uint8_t SamplePixel(const SourceFrame& f, const int x, const int y)
{
	const uint8_t* row = f.data.data() + static_cast<size_t>(y) * f.pitch;

	switch (f.pixel_format) {
	case PixelFormat::Indexed8: {
		const auto& c = f.palette[row[x]];
		return Luma(c.red, c.green, c.blue);
	}
	case PixelFormat::RGB555_Packed16: {
		const auto p = reinterpret_cast<const uint16_t*>(row)[x];
		return Luma(Expand5((p >> 10) & 0x1f),
		            Expand5((p >> 5) & 0x1f),
		            Expand5(p & 0x1f));
	}
	case PixelFormat::RGB565_Packed16: {
		const auto p = reinterpret_cast<const uint16_t*>(row)[x];
		return Luma(Expand5((p >> 11) & 0x1f),
		            Expand6((p >> 5) & 0x3f),
		            Expand5(p & 0x1f));
	}
	case PixelFormat::BGR24_ByteArray: {
		const uint8_t* p = row + static_cast<size_t>(x) * 3;
		return Luma(p[2], p[1], p[0]);
	}
	case PixelFormat::BGRX32_ByteArray: {
		const uint8_t* p = row + static_cast<size_t>(x) * 4;
		return Luma(p[2], p[1], p[0]);
	}
	}
	return 0;
}

// Box-filter downsample of the source frame to 160x100 grayscale.
static Grayscale Downsample(const SourceFrame& f)
{
	Grayscale gray = {};

	if (f.width <= 0 || f.height <= 0) {
		return gray;
	}

	for (int ty = 0; ty < ImageHeight; ++ty) {
		const int sy0 = ty * f.height / ImageHeight;
		const int sy1 = std::max(sy0 + 1, (ty + 1) * f.height / ImageHeight);

		for (int tx = 0; tx < ImageWidth; ++tx) {
			const int sx0 = tx * f.width / ImageWidth;
			const int sx1 = std::max(sx0 + 1,
			                         (tx + 1) * f.width / ImageWidth);

			int sum   = 0;
			int count = 0;
			for (int sy = sy0; sy < sy1 && sy < f.height; ++sy) {
				for (int sx = sx0; sx < sx1 && sx < f.width; ++sx) {
					const uint8_t s = SamplePixel(f, sx, sy);
					sum += linear_light ? LinearLut()[s] : s;
					++count;
				}
			}
			gray[ty * ImageWidth + tx] = static_cast<uint8_t>(
			        count ? sum / count : 0);
		}
	}

	return gray;
}

// Tone stage (autocontrast): stretch the 1st..99th percentile of the frame to
// full [0,255] before dithering. This is the convert/ `atkinson`-profile tone
// op; it is the proper fix for dark content (e.g. DOOM's dim attract/menu),
// which linear light alone crushes below the 1-bit threshold.
static void Autocontrast(Grayscale& g)
{
	std::array<int, 256> hist = {};
	for (const auto v : g) {
		++hist[v];
	}
	const int total  = static_cast<int>(g.size());
	const int cut     = total / 100; // 1% each tail
	int lo = 0, hi = 255, acc = 0;
	for (int i = 0; i < 256; ++i) {
		acc += hist[i];
		if (acc > cut) { lo = i; break; }
	}
	acc = 0;
	for (int i = 255; i >= 0; --i) {
		acc += hist[i];
		if (acc > cut) { hi = i; break; }
	}
	if (hi <= lo) {
		return; // flat frame; nothing to stretch
	}
	const int span = hi - lo;
	for (auto& v : g) {
		const int s = (static_cast<int>(v) - lo) * 255 / span;
		v = static_cast<uint8_t>(s < 0 ? 0 : (s > 255 ? 255 : s));
	}
}

// CLAHE -- Contrast-Limited Adaptive Histogram Equalization. Unlike global
// autocontrast (one stretch for the whole frame), CLAHE equalizes LOCALLY per
// tile, so it lifts detail out of dark corridors AND tames blown-out bright
// areas in the SAME frame -- the mixed-light DOOM case. The per-tile clip limit
// caps how hard any one luma bin is amplified (keeps flat near-black from boiling
// into noise), and bilinear interpolation between neighbouring tile mappings
// removes block seams. Operates in place on the 160x100 perceptual gray; cheap
// enough for real time on the host. clip_pct is the clip limit as a percent of a
// flat histogram's bin height (100 = 1x avg = strong clip; higher = gentler).
static void Clahe(Grayscale& g, int clip_pct)
{
	constexpr int TX = 8, TY = 4;                 // 8x4 tiles over 160x100
	constexpr int tileW = ImageWidth / TX;        // 20
	constexpr int tileH = ImageHeight / TY;       // 25
	constexpr int tilePix = tileW * tileH;        // 500
	static uint8_t lut[TY][TX][256];

	const int clip = std::max(2, clip_pct * tilePix / 256 / 100);

	for (int gy = 0; gy < TY; ++gy) {
		for (int gx = 0; gx < TX; ++gx) {
			int hist[256] = {};
			for (int y = 0; y < tileH; ++y) {
				for (int x = 0; x < tileW; ++x) {
					++hist[g[(gy * tileH + y) * ImageWidth +
					         (gx * tileW + x)]];
				}
			}
			int excess = 0;                       // clip + redistribute
			for (int i = 0; i < 256; ++i) {
				if (hist[i] > clip) {
					excess += hist[i] - clip;
					hist[i] = clip;
				}
			}
			const int add = excess / 256;
			const int rem = excess % 256;
			for (int i = 0; i < 256; ++i) {
				hist[i] += add;
			}
			for (int i = 0; i < rem; ++i) {
				++hist[i];
			}
			int cdf = 0;                          // CDF -> per-tile LUT
			for (int i = 0; i < 256; ++i) {
				cdf += hist[i];
				lut[gy][gx][i] = static_cast<uint8_t>(cdf * 255 / tilePix);
			}
		}
	}

	for (int y = 0; y < ImageHeight; ++y) {       // bilinear between tile LUTs
		int gy0, wy;
		const int fy = y - tileH / 2;
		if (fy < 0) { gy0 = 0; wy = 0; }
		else if (fy / tileH >= TY - 1) { gy0 = TY - 1; wy = 0; }
		else { gy0 = fy / tileH; wy = (fy % tileH) * 256 / tileH; }
		const int gy1 = (gy0 < TY - 1) ? gy0 + 1 : gy0;

		for (int x = 0; x < ImageWidth; ++x) {
			int gx0, wx;
			const int fx = x - tileW / 2;
			if (fx < 0) { gx0 = 0; wx = 0; }
			else if (fx / tileW >= TX - 1) { gx0 = TX - 1; wx = 0; }
			else { gx0 = fx / tileW; wx = (fx % tileW) * 256 / tileW; }
			const int gx1 = (gx0 < TX - 1) ? gx0 + 1 : gx0;

			const uint8_t v = g[y * ImageWidth + x];
			const int a = lut[gy0][gx0][v], b = lut[gy0][gx1][v];
			const int c = lut[gy1][gx0][v], d = lut[gy1][gx1][v];
			const int top = a + (b - a) * wx / 256;
			const int bot = c + (d - c) * wx / 256;
			g[y * ImageWidth + x] = static_cast<uint8_t>(
			        top + (bot - top) * wy / 256);
		}
	}
}

// Edge-detection (rotoscope) render. Detect edges on the FULL-resolution luma so
// fine structure survives, then collapse the binary edge map into the 160x100 box
// grid by max-pooling each cell's source region. The result is a glowing line
// drawing of the scene -- walls/sprites/HUD outlined, flat interiors dark. This is
// the convert/ `roto`/edge path (Sobel + threshold, NO dither), the findings'
// most temporally-stable, most-legible choice for video (flat regions don't boil).
static Frame EncodeEdge(const SourceFrame& f)
{
	Mono mono   = {};
	const int w = f.width;
	const int h = f.height;
	if (w < 3 || h < 3) {
		return PackBoxes(mono);
	}

	// Full-res luma (linear-light if configured) — the gradient input.
	std::vector<uint8_t> luma(static_cast<size_t>(w) * h);
	for (int y = 0; y < h; ++y) {
		for (int x = 0; x < w; ++x) {
			const uint8_t s = SamplePixel(f, x, y);
			luma[static_cast<size_t>(y) * w + x] =
			        linear_light ? LinearLut()[s] : s;
		}
	}

	auto at = [&](int x, int y) -> int {
		x = x < 0 ? 0 : (x >= w ? w - 1 : x);
		y = y < 0 ? 0 : (y >= h ? h - 1 : y);
		return luma[static_cast<size_t>(y) * w + x];
	};

	// Sobel gradient magnitude (L1 approximation), tracking the frame peak so the
	// threshold is relative to this frame's strongest edge (like normalize-by-max).
	std::vector<int> mag(static_cast<size_t>(w) * h, 0);
	int peak = 0;
	for (int y = 0; y < h; ++y) {
		for (int x = 0; x < w; ++x) {
			const int gx = (at(x + 1, y - 1) + 2 * at(x + 1, y) +
			                at(x + 1, y + 1)) -
			               (at(x - 1, y - 1) + 2 * at(x - 1, y) +
			                at(x - 1, y + 1));
			const int gy = (at(x - 1, y + 1) + 2 * at(x, y + 1) +
			                at(x + 1, y + 1)) -
			               (at(x - 1, y - 1) + 2 * at(x, y - 1) +
			                at(x + 1, y - 1));
			const int m = (gx < 0 ? -gx : gx) + (gy < 0 ? -gy : gy);
			mag[static_cast<size_t>(y) * w + x] = m;
			if (m > peak) {
				peak = m;
			}
		}
	}
	if (peak <= 0) {
		return PackBoxes(mono); // flat frame -> all dark
	}
	const int thresh = std::max(1, peak * edge_thresh_pct / 100);

	// Max-pool: a box lights if ANY source pixel in its region is an edge.
	for (int ty = 0; ty < ImageHeight; ++ty) {
		const int sy0 = ty * h / ImageHeight;
		const int sy1 = std::max(sy0 + 1, (ty + 1) * h / ImageHeight);
		for (int tx = 0; tx < ImageWidth; ++tx) {
			const int sx0 = tx * w / ImageWidth;
			const int sx1 = std::max(sx0 + 1, (tx + 1) * w / ImageWidth);
			uint8_t lit = 0;
			for (int sy = sy0; sy < sy1 && sy < h && !lit; ++sy) {
				for (int sx = sx0; sx < sx1 && sx < w; ++sx) {
					if (mag[static_cast<size_t>(sy) * w + sx] >= thresh) {
						lit = 1;
						break;
					}
				}
			}
			mono[ty * ImageWidth + tx] = lit;
		}
	}
	return PackBoxes(mono);
}

static Frame Encode(const SourceFrame& f)
{
	if (dither_mode == DitherMode::Edge) {
		return EncodeEdge(f);
	}
	Grayscale gray = Downsample(f);
	if (autocontrast_on) {
		Autocontrast(gray);
	}
	Mono mono = {};
	switch (dither_mode) {
	case DitherMode::Bayer:     mono = BayerDither(gray); break;
	case DitherMode::BlueNoise: mono = BlueNoiseDither(gray); break;
	case DitherMode::Atkinson:  mono = AtkinsonDither(gray); break;
	default:                    mono = FloydSteinbergDither(gray); break;
	}
	return PackBoxes(mono);
}

// Shaded encode: downsample (averaging in linear light when configured), re-encode
// to perceptual so the per-cell amber levels match visible brightness, then
// block-truncate into a 4000-byte char+attr page. The byte format is identical to
// demo/shade.py, so demo/render.py (the SAME shader the player uses) renders it.
static ShadedPage EncodeShaded(const SourceFrame& f)
{
	Grayscale gray = Downsample(f);
	if (linear_light) {
		const auto& enc = SrgbEncodeLut();
		for (auto& v : gray) {
			v = enc[v];
		}
	}
	// CLAHE: local contrast before shading -- lifts dark corridors and tames
	// bright areas in the same frame (the mixed-light DOOM case). Runs on the
	// perceptual gray, before the mid-tone gamma + 3-level truncation below.
	if (clahe_on) {
		Clahe(gray, clahe_clip_pct);
	}
	// Mid-tone gamma to lift more cells to the FULL level (keeps black at OFF).
	// Built once per gamma value; 100 (linear) skips the whole pass.
	if (shade_gamma_pct != 100) {
		static int cached_pct = -1;
		static std::array<uint8_t, 256> glut = {};
		if (cached_pct != shade_gamma_pct) {
			const double g = shade_gamma_pct / 100.0;
			for (int i = 0; i < 256; ++i) {
				glut[i] = static_cast<uint8_t>(std::lround(
				        std::pow(i / 255.0, g) * 255.0));
			}
			cached_pct = shade_gamma_pct;
		}
		for (auto& v : gray) {
			v = glut[v];
		}
	}
	// No per-frame autocontrast here: with only 3 levels a per-frame stretch
	// would pump the amber tone frame-to-frame (shade.py likewise quantises the
	// raw perceptual luma; encode_shaded.py uses a fixed GLOBAL curve instead).
	return PackShaded(gray);
}

// --- UDP video transport (BXVU) -------------------------------------------
// Real-time, loss-tolerant video so a slow 286 client can never deadlock TCP
// flow control (concepts/udp-video-leg.md). POSIX datagram socket; clients
// subscribe with a "BXVU" keepalive; each frame is app-fragmented and sent to
// every live endpoint. No window, no retransmit -> a late/lost frame is just
// skipped (latest-wins for free).
struct UdpEndpoint {
	uint32_t ip   = 0; // network byte order
	uint16_t port = 0; // network byte order
	int64_t  seen = 0; // steady_clock ms of last keepalive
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
	sockaddr_in a    = {};
	a.sin_family     = AF_INET;
	a.sin_addr.s_addr = htonl(INADDR_ANY);
	a.sin_port       = htons(port);
	if (bind(fd, reinterpret_cast<sockaddr*>(&a), sizeof(a)) < 0) {
		close(fd);
		return -1;
	}
	return fd;
}

// Drain pending keepalives: add/refresh each sender, prune the stale.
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
			LOG_INFO("BOXSTREAM: UDP client subscribed from %s:%u", a,
			         ntohs(src.sin_port));
			eps.push_back({src.sin_addr.s_addr, src.sin_port, NowMs()});
		}
	}
	const int64_t cutoff = NowMs() - BoxUdpClientTimeoutMs;
	eps.erase(std::remove_if(eps.begin(), eps.end(),
	                         [cutoff](const UdpEndpoint& e) {
		                         return e.seen < cutoff;
	                         }),
	          eps.end());
}

// Fragment one frame's payload (BXVU header per datagram) and send each
// fragment to every subscribed endpoint.
static void BroadcastFramedUdp(const int fd, std::vector<UdpEndpoint>& eps,
                               const char kind, const uint8_t* payload,
                               const int len, const uint16_t seq)
{
	const int fragCnt = (len + BoxUdpChunk - 1) / BoxUdpChunk;
	if (fragCnt < 1 || fragCnt > 255) {
		return;
	}
	uint8_t dg[BoxUdpHeaderLen + BoxUdpChunk];
	for (int idx = 0; idx < fragCnt; ++idx) {
		const int off   = idx * BoxUdpChunk;
		const int chunk = (len - off < BoxUdpChunk) ? (len - off) : BoxUdpChunk;
		dg[0] = static_cast<uint8_t>(kind);
		dg[1] = static_cast<uint8_t>(fragCnt);
		dg[2] = static_cast<uint8_t>(idx);
		dg[3] = 0;
		dg[4] = static_cast<uint8_t>(seq & 0xFF);
		dg[5] = static_cast<uint8_t>((seq >> 8) & 0xFF);
		dg[6] = static_cast<uint8_t>(len & 0xFF);
		dg[7] = static_cast<uint8_t>((len >> 8) & 0xFF);
		memcpy(dg + BoxUdpHeaderLen, payload + off, static_cast<size_t>(chunk));
		const size_t dlen = static_cast<size_t>(BoxUdpHeaderLen + chunk);
		for (auto& e : eps) {
			sockaddr_in a     = {};
			a.sin_family      = AF_INET;
			a.sin_addr.s_addr = e.ip;
			a.sin_port        = e.port;
			sendto(fd, dg, dlen, 0, reinterpret_cast<sockaddr*>(&a),
			       sizeof(a));
		}
	}
}

// Prepend the 4-byte BXV2 frame header [type][kind][len-lo][len-hi] to a payload
// and broadcast the whole framed buffer to every client (latest-wins-per-kind is
// handled upstream; here we just push one already-chosen frame). A client that
// errors or can't keep up is dropped.
static void BroadcastFramed(std::vector<std::unique_ptr<NETClientSocket>>& clients,
                            const BoxFrameType type, const char kind,
                            const uint8_t* payload, const int len)
{
	std::vector<uint8_t> buf;
	buf.reserve(static_cast<size_t>(FrameHeaderLen) + len);
	buf.push_back(static_cast<uint8_t>(type));
	buf.push_back(static_cast<uint8_t>(kind));
	buf.push_back(static_cast<uint8_t>(len & 0xFF));
	buf.push_back(static_cast<uint8_t>((len >> 8) & 0xFF));
	buf.insert(buf.end(), payload, payload + len);

	for (auto it = clients.begin(); it != clients.end();) {
		auto& client = *it;
		if (!client->isopen ||
		    !client->SendArray(buf.data(), check_cast<uint16_t>(buf.size()))) {
			it = clients.erase(it);
		} else {
			++it;
		}
	}
}

static void Run(const uint16_t port, const uint16_t udp_port)
{
	auto server = std::make_unique<TCPServerSocket>(port);
	if (!server->isopen) {
		LOG_WARNING("BOXSTREAM: Failed to bind TCP port %u", port);
		return;
	}
	LOG_INFO("BOXSTREAM: Serving 160x100 box pages on TCP port %u", port);

	// Optional UDP video transport (the loss-tolerant leg for slow clients).
	int udp_fd = -1;
	if (udp_port != 0) {
		udp_fd = UdpOpen(udp_port);
		if (udp_fd < 0) {
			LOG_WARNING("BOXSTREAM: Failed to bind UDP port %u", udp_port);
		} else {
			LOG_INFO("BOXSTREAM: UDP video transport on port %u", udp_port);
		}
	}
	std::vector<UdpEndpoint> udp_eps = {};
	uint16_t udp_seq                 = 0;
	int64_t  last_udp_ms             = 0; // for the optional UDP frame-rate cap

	std::vector<std::unique_ptr<NETClientSocket>> clients = {};

	for (;;) {
		SourceFrame frame          = {};
		std::vector<uint8_t> text  = {};
		PendingKind kind           = PendingKind::Graphics;
		bool got_frame             = false;
		{
			std::unique_lock lock(frame_mutex);
			// Wake on a new frame or stop; the timeout also lets us
			// poll for new connections while the stream is idle.
			frame_cv.wait_for(lock, 100ms, [] {
				return has_pending_frame || stop_worker;
			});
			if (stop_worker) {
				break;
			}
			if (has_pending_frame) {
				kind = pending_kind;
				if (kind == PendingKind::Graphics) {
					frame = std::move(pending_frame);
				} else {
					text = std::move(pending_text);
				}
				has_pending_frame = false;
				got_frame         = true;
			}
		}

		// Accept any newly-connected TCP clients (non-blocking). Greet each
		// with the 4-byte BXV2 magic so it can sync the typed-frame stream.
		while (auto* c = server->Accept()) {
			char addr[128] = {};
			c->GetRemoteAddressString(addr);
			LOG_INFO("BOXSTREAM: Client connected from %s", addr);
			if (c->SendArray(reinterpret_cast<const uint8_t*>(ProtoGreeting),
			                 ProtoGreetingLen)) {
				clients.emplace_back(c);
			} else {
				delete c;
			}
		}

		// Refresh UDP subscribers (BXVU keepalives) and prune the stale.
		if (udp_fd >= 0) {
			UdpServiceSubscribers(udp_fd, udp_eps);
		}

		const bool have_tcp = !clients.empty();
		const bool have_udp = (udp_fd >= 0) && !udp_eps.empty();
		if (got_frame && (have_tcp || have_udp)) {
			// Encode the frame ONCE, then fan out to both transports.
			std::vector<uint8_t> payload = {};
			BoxFrameType ftype           = BoxFrameType::Graphics;
			char fkind                   = KindGraphics;
			if (kind == PendingKind::Graphics) {
				if (shaded_mode) {
					const ShadedPage sp = EncodeShaded(frame);
					payload.assign(sp.data(), sp.data() + sp.size());
					ftype = BoxFrameType::Shaded;
					fkind = KindShaded;
				} else {
					const Frame encoded = Encode(frame);
					payload.assign(encoded.data(),
					               encoded.data() + encoded.size());
					ftype = BoxFrameType::Graphics;
					fkind = KindGraphics;
				}
			} else {
				payload.assign(text.data(), text.data() + text.size());
				ftype = BoxFrameType::Text;
				fkind = KindText;
			}
			if (have_tcp) {
				BroadcastFramed(clients, ftype, fkind, payload.data(),
				                static_cast<int>(payload.size()));
			}
			if (have_udp) {
				// Optional frame-rate cap: a slow client (e.g. the 286 +
				// NE2000-over-WiFi) drowns if we blast every presented frame
				// -- its receive ring overruns and drops ~everything. Pace the
				// stream below what it can drain; UDP is latest-wins so we just
				// skip the in-between frames.
				bool send_now = true;
				if (udp_fps > 0) {
					const int64_t now = NowMs();
					if (now - last_udp_ms < 1000 / udp_fps) {
						send_now = false;
					} else {
						last_udp_ms = now;
					}
				}
				if (send_now) {
					BroadcastFramedUdp(udp_fd, udp_eps, fkind,
					                   payload.data(),
					                   static_cast<int>(payload.size()),
					                   udp_seq++);
				}
			}
		}
	}

	if (udp_fd >= 0) {
		close(udp_fd);
	}
}

static void InitConfigSettings(SectionProp& section)
{
	using enum Property::Changeable::Value;

	auto enabled = section.AddBool("boxstream_enabled", OnlyAtStart, false);
	enabled->SetHelp(
	        "Stream the emulated display over TCP as mode-aware 'BXV2' typed frames\n"
	        "(disabled by default). On connect the server greets with 'BXV2', then sends\n"
	        "typed frames (4-byte header [type][kind][len16]): in a GRAPHICS mode each\n"
	        "presented frame is downsampled, dithered and packed into a 2000-byte box\n"
	        "page ('G'); in a TEXT mode the guest's real 80x25 char+attr screen (4000\n"
	        "bytes, 'T') is sent verbatim so colours and box-drawing characters survive.\n"
	        "The receiver keys off the kind changing to swap its font table.\n"
	        "\n"
	        "Note: the server listens on all network interfaces so any client on your\n"
	        "network can connect.");

	auto port = section.AddInt("boxstream_port", OnlyAtStart, 6400);
	port->SetMinMax(1, 0xFFFF);
	port->SetHelp("TCP port the stream server listens on.");

	auto clahe = section.AddBool("boxstream_clahe", OnlyAtStart, false);
	clahe->SetHelp(
	        "Apply CLAHE (Contrast-Limited Adaptive Histogram Equalization) before\n"
	        "shading (default false). Unlike global autocontrast, it equalizes\n"
	        "LOCALLY per tile, so it lifts detail out of dark corridors AND tames\n"
	        "blown-out bright areas in the same frame -- best for mixed-light DOOM.\n"
	        "Tune strength with boxstream_clahe_clip.");

	auto claheclip = section.AddInt("boxstream_clahe_clip", OnlyAtStart, 300);
	claheclip->SetMinMax(100, 1000);
	claheclip->SetHelp(
	        "CLAHE clip limit as a percent of a flat histogram's bin height\n"
	        "(default 300). LOWER = stronger local contrast but more noise lift in\n"
	        "flat areas; HIGHER = gentler, closer to plain equalization.");

	auto ufps = section.AddInt("boxstream_udp_fps", OnlyAtStart, 0);
	ufps->SetMinMax(0, 120);
	ufps->SetHelp(
	        "Cap the UDP video frame rate to this many fps (0 = unthrottled,\n"
	        "default). A slow client (286 + NE2000-over-WiFi) can't drain a full-\n"
	        "rate UDP blast -- its receive ring overruns and drops ~everything --\n"
	        "so pacing the stream below its drain rate is what makes UDP usable.\n"
	        "UDP is latest-wins, so the skipped frames simply don't get sent.");

	auto udp_port = section.AddInt("boxstream_udp_port", OnlyAtStart, 0);
	udp_port->SetMinMax(0, 0xFFFF);
	udp_port->SetHelp(
	        "Also serve the SAME video over UDP on this port (0 = off, default).\n"
	        "UDP is the loss-tolerant real-time transport for slow clients (e.g. the\n"
	        "286 BOXALL leg): no TCP flow-control window, no retransmit, so a client\n"
	        "that falls behind drops frames instead of deadlocking the stream. The\n"
	        "TCP port above keeps working in parallel (for BOXVIEW). A client\n"
	        "subscribes by sending a 4-byte 'BXVU' keepalive ~1x/sec; frames are\n"
	        "app-fragmented (see box_proto.h).");

	auto dither = section.AddString("boxstream_dither", OnlyAtStart, "bluenoise");
	dither->SetHelp(
	        "How each frame is reduced to 1 bit per box:\n"
	        "  bluenoise  void-and-cluster ordered mask (default). Temporally\n"
	        "             stable, so static areas don't shimmer -- best for video.\n"
	        "  bayer      8x8 ordered matrix; also stable, but visibly structured.\n"
	        "  atkinson   error diffusion that keeps only 6/8 of the error: crisp,\n"
	        "             high-contrast, best for title/HUD legibility (boils on motion).\n"
	        "  floyd      Floyd-Steinberg error diffusion. Sharpest on a still, but\n"
	        "             it 'boils' frame-to-frame on motion. Byte-identical to the\n"
	        "             demo/boxlib reference pipeline.\n"
	        "  edge       NO dither: Sobel edge detection -> a glowing line drawing\n"
	        "             of the scene (flat interiors dark, outlines lit). The most\n"
	        "             temporally-stable, most-legible look for video; tune with\n"
	        "             boxstream_edge_thresh.");

	auto ethresh = section.AddInt("boxstream_edge_thresh", OnlyAtStart, 10);
	ethresh->SetMinMax(1, 100);
	ethresh->SetHelp(
	        "Edge mode only: a box lights when its region holds a Sobel gradient at\n"
	        "or above this percent of the frame's peak gradient (default 10). Lower\n"
	        "draws more/fainter lines; higher keeps only the strongest edges.");

	auto sgamma = section.AddInt("boxstream_shade_gamma", OnlyAtStart, 60);
	sgamma->SetMinMax(10, 300);
	sgamma->SetHelp(
	        "Shaded mode only: mid-tone gamma as a percent (100 = linear/off,\n"
	        "default 60). The panel has only dim/full lit levels, so a cell goes\n"
	        "FULL only when its lit pixels are bright -- raw DOOM rarely is, leaving\n"
	        "the image mostly DIM. A value below 100 lifts mid-tones toward full\n"
	        "(keeping true blacks OFF); lower = brighter/more full. Tune on the panel.");

	auto shaded = section.AddBool("boxstream_shaded", OnlyAtStart, false);
	shaded->SetHelp(
	        "Stream SHADED 4000-byte char+attr 'S' frames instead of the 1-bit\n"
	        "2000-byte box page (default false). Each 80x25 cell carries its 2x4 box\n"
	        "pattern PLUS a per-cell amber level (the plasma's half-intensity lever):\n"
	        "four brightness levels via block-truncation, not pure on/off. Byte-\n"
	        "identical to demo/shade.py and rendered by the same shader (demo/\n"
	        "render.py, shading=halfcell) the offline player uses. Overrides\n"
	        "boxstream_dither. The receiver must understand 'S' frames.");

	auto linear = section.AddBool("boxstream_linear", OnlyAtStart, true);
	linear->SetHelp(
	        "Downsample and dither in linear light (default true). Gives correct\n"
	        "blacks/midtones instead of a washed-out, too-bright image. The single\n"
	        "biggest quality win; turn off only to match the old perceptual-space\n"
	        "output.");

	auto autoc = section.AddBool("boxstream_autocontrast", OnlyAtStart, true);
	autoc->SetHelp(
	        "Stretch each frame's 1st..99th percentile to the full range before\n"
	        "dithering (default true). The convert/ tone stage: it rescues dark\n"
	        "content (dim game scenes/menus) that linear light would otherwise\n"
	        "crush to near-black, without washing out bright frames.");
}

} // namespace BoxStream

void BOXSTREAM_SubmitFrame(const RenderedImage& image)
{
	using namespace BoxStream;

	if (!is_enabled) {
		return;
	}

	const auto bytes = static_cast<size_t>(image.params.height) * image.pitch;

	{
		std::lock_guard lock(frame_mutex);
		// Latest-wins: overwrite any frame the worker hasn't taken yet,
		// so the stream never lags behind the emulated output.
		pending_frame.data.assign(image.image_data, image.image_data + bytes);
		pending_frame.width        = image.params.width;
		pending_frame.height       = image.params.height;
		pending_frame.pitch        = image.pitch;
		pending_frame.pixel_format = image.params.pixel_format;
		pending_frame.palette      = image.palette;
		pending_kind               = PendingKind::Graphics;
		has_pending_frame          = true;
	}
	frame_cv.notify_one();
}

void BOXSTREAM_SubmitText(const uint8_t* char_attr, const int bytes)
{
	using namespace BoxStream;

	if (!is_enabled || !char_attr || bytes <= 0) {
		return;
	}

	{
		std::lock_guard lock(frame_mutex);
		// Latest-wins, same single slot as graphics; tagged TEXT.
		pending_text.assign(char_attr, char_attr + bytes);
		pending_kind      = PendingKind::Text;
		has_pending_frame = true;
	}
	frame_cv.notify_one();
}

bool BOXSTREAM_IsEnabled()
{
	return BoxStream::is_enabled;
}

void BOXSTREAM_Init()
{
	using namespace BoxStream;

	auto section = get_section("boxstream");
	if (!section->GetBool("boxstream_enabled")) {
		return;
	}

	const auto port = check_cast<uint16_t>(section->GetInt("boxstream_port"));
	const auto udp_port = check_cast<uint16_t>(section->GetInt("boxstream_udp_port"));

	const std::string d = section->GetString("boxstream_dither");
	dither_mode = (d == "floyd")    ? DitherMode::Floyd
	            : (d == "bayer")    ? DitherMode::Bayer
	            : (d == "atkinson") ? DitherMode::Atkinson
	            : (d == "edge")     ? DitherMode::Edge
	                                : DitherMode::BlueNoise;
	linear_light    = section->GetBool("boxstream_linear");
	autocontrast_on = section->GetBool("boxstream_autocontrast");
	edge_thresh_pct = section->GetInt("boxstream_edge_thresh");
	shaded_mode     = section->GetBool("boxstream_shaded");
	shade_gamma_pct = section->GetInt("boxstream_shade_gamma");
	udp_fps         = section->GetInt("boxstream_udp_fps");
	clahe_on        = section->GetBool("boxstream_clahe");
	clahe_clip_pct  = section->GetInt("boxstream_clahe_clip");
	LOG_INFO("BOXSTREAM: dither=%s linear=%s autocontrast=%s edge_thresh=%d%% shaded=%s",
	         d.c_str(), linear_light ? "true" : "false",
	         autocontrast_on ? "true" : "false", edge_thresh_pct,
	         shaded_mode ? "true" : "false");

	stop_worker    = false;
	worker_thread  = std::thread(Run, port, udp_port);
	worker_running = true;
	is_enabled     = true;
}

void BOXSTREAM_Destroy()
{
	using namespace BoxStream;

	if (!worker_running) {
		return;
	}
	{
		std::lock_guard lock(frame_mutex);
		stop_worker = true;
	}
	frame_cv.notify_one();
	worker_thread.join();

	worker_running = false;
	is_enabled     = false;
}

void BOXSTREAM_AddConfigSection(const ConfigPtr& conf)
{
	assert(conf);

	auto section = conf->AddSection("boxstream");
	BoxStream::InitConfigSettings(*section);
}
