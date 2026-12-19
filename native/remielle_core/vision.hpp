#pragma once

#include <cstddef>
#include <cstdint>
#include <span>
#include <array>
#include <vector>

namespace remielle {
constexpr std::size_t max_pixels = 4096u * 4096u;

// One invocation borrows one immutable crop. No frame pointer survives a call.
struct Image {
    std::span<const std::uint8_t> bytes;
    std::size_t width;
    std::size_t height;
};

int measure_gray(Image gray, int low, int high, int maximum, int split_low,
                 int split_high, bool background);
void pack_rgb(Image rgb, std::span<float> output, std::size_t width, std::size_t height);

using Color = std::array<int, 3>;
int color_span(Image pixels, Color low, Color high, int maximum);

// The caller owns the score ordering, including the exact treatment of ties.
constexpr std::size_t max_candidates = 16384;
std::vector<int> nms_sorted(std::span<const float> xyxy, float threshold);
}  // namespace remielle
