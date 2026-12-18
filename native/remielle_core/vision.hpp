#pragma once

#include <cstddef>
#include <cstdint>
#include <span>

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
}  // namespace remielle
