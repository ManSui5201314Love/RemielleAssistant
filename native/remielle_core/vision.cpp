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
}  // namespace remielle
