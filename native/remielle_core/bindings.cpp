#include "vision.hpp"

#include <pybind11/numpy.h>
#include <pybind11/stl.h>
#include <pybind11/pybind11.h>

namespace py = pybind11;

namespace {
remielle::Image checked_image(const py::array& frame, int channels) {
    if (!frame.dtype().is(py::dtype::of<std::uint8_t>()) ||
        !(frame.flags() & py::array::c_style) || frame.ndim() != (channels == 1 ? 2 : 3) ||
        (channels != 1 && frame.shape(2) != channels) ||
        frame.shape(0) <= 0 || frame.shape(1) <= 0) {
        throw py::value_error("expected contiguous uint8 image");
    }
    const auto h = static_cast<std::size_t>(frame.shape(0));
    const auto w = static_cast<std::size_t>(frame.shape(1));
    if (w > remielle::max_pixels / h) throw py::value_error("image exceeds pixel limit");
    const auto *data = static_cast<const std::uint8_t *>(frame.data());
    return {{data, w * h * channels}, w, h};
}

int measure_gray(const py::array& frame, int low, int high, int maximum,
                 int split_low, int split_high, bool background) {
    const auto gray = checked_image(frame, 1);
    // Avoid a GIL hand-off for tiny one-row gauges.
    return remielle::measure_gray(gray, low, high, maximum, split_low, split_high, background);
}

py::array_t<float> pack_rgb(const py::array& frame, int width, int height) {
    const auto rgb = checked_image(frame, 3);
    if (width <= 0 || height <= 0 || static_cast<std::size_t>(width) < rgb.width ||
        static_cast<std::size_t>(height) < rgb.height ||
        static_cast<std::size_t>(width) > remielle::max_pixels / height) {
        throw py::value_error("invalid model dimensions");
    }
    py::array_t<float> output({1, 3, height, width});
    std::span<float> buffer(output.mutable_data(), static_cast<std::size_t>(output.size()));
    {
        py::gil_scoped_release release;
        remielle::pack_rgb(rgb, buffer, width, height);
    }
    return output;
}

int color_span(const py::array& frame, remielle::Color low, remielle::Color high, int maximum) {
    const auto image = checked_image(frame, 3);
    if (image.width * image.height < 4096) return remielle::color_span(image, low, high, maximum);
    py::gil_scoped_release release;
    return remielle::color_span(image, low, high, maximum);
}

std::vector<int> nms_sorted(const py::array& boxes, float threshold) {
    if (!boxes.dtype().is(py::dtype::of<float>()) || !(boxes.flags() & py::array::c_style) ||
        boxes.ndim() != 2 || boxes.shape(1) != 4 ||
        static_cast<std::size_t>(boxes.shape(0)) > remielle::max_candidates ||
        reinterpret_cast<std::uintptr_t>(boxes.data()) % alignof(float) != 0)
        throw py::value_error("expected aligned float32 array of shape (N, 4)");
    std::span<const float> input(static_cast<const float*>(boxes.data()), static_cast<std::size_t>(boxes.size()));
    if (boxes.shape(0) < 64) return remielle::nms_sorted(input, threshold);
    py::gil_scoped_release release;
    return remielle::nms_sorted(input, threshold);
}
}  // namespace

void bind_portrait(py::module_& module);

PYBIND11_MODULE(_native, module) {
    bind_portrait(module);
    module.attr("API_VERSION") = 2;
    module.def("color_span", &color_span, py::arg("frame").noconvert(), py::arg("low"),
               py::arg("high"), py::arg("maximum"));
    module.def("nms_sorted", &nms_sorted, py::arg("boxes").noconvert(), py::arg("threshold"));
    module.def("measure_gray", &measure_gray, py::arg("gray").noconvert(), py::arg("low"),
               py::arg("high"), py::arg("maximum"), py::arg("split_low"),
               py::arg("split_high"), py::arg("background"));
    module.def("pack_rgb", &pack_rgb, py::arg("rgb").noconvert(), py::arg("width"), py::arg("height"));
}
