#include "vision.hpp"

#include <algorithm>
#include <array>
#include <stdexcept>

namespace remielle {
namespace {
constexpr auto normalized = [] {
    std::array<float, 256> lut{};
    for (std::size_t i = 0; i < lut.size(); ++i) {
        lut[i] = static_cast<float>(i) / 255.0f;
    }
    return lut;
}();

void validate(Image image, std::size_t channels) {
    if (!image.width || !image.height || image.width > max_pixels / image.height ||
        image.bytes.size() != image.width * image.height * channels) {
        throw std::invalid_argument("invalid image storage or dimensions");
    }
}
}  // namespace

int measure_gray(Image gray, int low, int high, int maximum, int split_low,
                 int split_high, bool background) {
    validate(gray, 1);
    if (low < 0 || high > 255 || high < low || maximum < 1 || maximum > 65535 ||
        !((split_low == -1 && split_high == -1) ||
          (split_low >= 0 && split_low <= split_high && split_high <= 255 && !background))) {
        throw std::invalid_argument("invalid bar thresholds");
    }
    // Comparing integer sums with scaled bounds is exact for a column mean.
    const auto rows = static_cast<std::int64_t>(gray.height);
    std::size_t used = 0, last = 0;
    bool first_in_range = false;
    std::size_t first = gray.width;
    for (std::size_t x = 0; x < gray.width; ++x) {
        std::int64_t sum = gray.bytes[x];
        for (std::size_t y = 1; y < gray.height; ++y) {
            sum += gray.bytes[y * gray.width + x];
        }
        if (sum >= split_low * rows && sum <= split_high * rows) continue;
        const bool hit = sum >= low * rows && sum <= high * rows;
        if (!used) first_in_range = hit;
        // With a background threshold, follow the span of the leftmost colour.
        if (background ? hit == first_in_range : hit) {
            first = std::min(first, used);
            last = used + 1;
        }
        ++used;
    }
    if (used == 0 || last == 0) return 0;
    const auto span = last - first;
    const auto length = background && first_in_range ? used - span : span;
    return static_cast<int>(static_cast<std::uint64_t>(length) * maximum / used);
}

void pack_rgb(Image rgb, std::span<float> output, std::size_t width, std::size_t height) {
    validate(rgb, 3);
    if (width < rgb.width || height < rgb.height || width > max_pixels / height ||
        output.size() != width * height * 3) {
        throw std::invalid_argument("invalid tensor storage or dimensions");
    }
    const auto plane = width * height;
    const auto *src = rgb.bytes.data();
    for (std::size_t y = 0; y < rgb.height; ++y) {
        float *r = output.data() + y * width;
        float *g = r + plane;
        float *b = g + plane;
        for (std::size_t x = 0; x < rgb.width; ++x, src += 3) {
            r[x] = normalized[src[0]];
            g[x] = normalized[src[1]];
            b[x] = normalized[src[2]];
        }
        if (rgb.width < width) {
            for (auto *channel : {r, g, b}) {
                std::fill(channel + rgb.width, channel + width, normalized[114]);
            }
        }
    }
    for (std::size_t c = 0; c < 3; ++c) {
        auto *base = output.data() + c * plane;
        std::fill(base + width * rgb.height, base + plane, normalized[114]);
    }
}

int color_span(Image pixels, Color low, Color high, int maximum) {
    validate(pixels, 3);
    for (int i = 0; i < 3; ++i) {
        if (low[i] < 0 || high[i] < 0 || low[i] > 255 || high[i] > 255 ||
            (i && low[i] > high[i])) throw std::invalid_argument("invalid color range");
    }
    if (maximum < 1 || maximum > 65535) throw std::invalid_argument("invalid gauge scale");
    // Only the hue channel wraps. Keep OpenCV's integer RGB -> HSV rounding.
    const bool wrap = low[0] > high[0];
    auto hit = [&](const std::uint8_t* p) {
        if (p[1] < low[1] || p[1] > high[1] || p[2] < low[2] || p[2] > high[2]) return false;
        return wrap ? p[0] >= low[0] || p[0] <= high[0] : p[0] >= low[0] && p[0] <= high[0];
    };
    auto left = pixels.width;
    std::size_t end = 0;
    for (std::size_t y = 0; y < pixels.height; ++y) {
        const auto* row = pixels.bytes.data() + y * pixels.width * 3;
        for (std::size_t x = 0; x < left; ++x) {
            if (hit(row + 3 * x)) { left = x; break; }
        }
        if (left == pixels.width) continue;
        for (auto x = pixels.width; x > end && x > left; --x) {
            if (hit(row + 3 * (x - 1))) { end = x; break; }
        }
        if (!left && end == pixels.width) return maximum;
    }
    if (end <= left) return 0;
    return static_cast<int>((end - left) * maximum / pixels.width);
}

std::vector<int> nms_sorted(std::span<const float> boxes, float threshold) {
    const auto n = boxes.size() / 4;
    if (boxes.size() % 4 || n > max_candidates || !(threshold >= 0 && threshold <= 1))
        throw std::invalid_argument("invalid NMS input");
    std::vector<float> area(n);
    std::vector<int> keep;
    keep.reserve(n);
    std::vector<std::uint8_t> removed(n, 0);
    for (std::size_t i = 0; i < n; ++i) {
        const auto* b = boxes.data() + i * 4;
        area[i] = (b[2] - b[0]) * (b[3] - b[1]);
    }
    for (std::size_t i = 0; i < n; ++i) {
        if (removed[i]) continue;
        keep.push_back(static_cast<int>(i));
        const auto* a = boxes.data() + i * 4;
        for (std::size_t j = i + 1; j < n; ++j) {
            if (removed[j]) continue;
            const auto* b = boxes.data() + j * 4;
            const float w = std::max(0.f, std::min(a[2], b[2]) - std::max(a[0], b[0]));
            const float h = std::max(0.f, std::min(a[3], b[3]) - std::max(a[1], b[1]));
            const float overlap = w * h;
            const float total = area[i] + area[j] - overlap;
            // Keep the strict threshold and float32 operation order of the NumPy path.
            if (total == 0.f || !(overlap / total < threshold)) removed[j] = 1;
        }
    }
    return keep;
}
}  // namespace remielle
