// Orthographic PMX preview. All buffers are owned by the rendering job.
#include <pybind11/numpy.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <stdexcept>

namespace py = pybind11;
namespace {
template<class T>
void require_array(const py::array& a, int rank, bool output=false) {
    if (a.ndim() != rank || !(a.flags() & py::array::c_style) ||
        !a.dtype().is(py::dtype::of<T>()) || (output && !a.writeable()) ||
        reinterpret_cast<uintptr_t>(a.data()) % alignof(T) != 0)
        throw std::invalid_argument("invalid portrait buffer");
}

void paint_layer(py::array surface, py::array depth, const py::array& vertices,
                 const py::array& indices, const py::array& texture, float opacity) {
    require_array<uint8_t>(surface, 3, true);
    require_array<float>(depth, 2, true);
    require_array<float>(vertices, 2);
    require_array<int32_t>(indices, 1);
    require_array<uint8_t>(texture, 3);
    auto height = surface.shape(0), width = surface.shape(1);
    auto tw = texture.shape(1), th = texture.shape(0);
    if (width < 1 || height < 1 || width > 1024 || height > 1024 || surface.shape(2) != 4 ||
        depth.shape(0) != height || depth.shape(1) != width || vertices.shape(1) != 6 ||
        vertices.shape(0) > 300000 || indices.size() % 3 || indices.size() > 1200000 ||
        tw < 1 || th < 1 || tw > 8192 || th > 8192 || texture.shape(2) != 4 ||
        !(opacity >= 0 && opacity <= 1)) throw std::invalid_argument("invalid portrait dimensions");
    auto* dst = static_cast<uint8_t*>(surface.mutable_data());
    auto* zmap = static_cast<float*>(depth.mutable_data());
    const auto* v = static_cast<const float*>(vertices.data());
    const auto* f = static_cast<const int32_t*>(indices.data());
    const auto* tex = static_cast<const uint8_t*>(texture.data());
    const auto count = indices.size(), n = vertices.shape(0);
    py::gil_scoped_release release;
    int64_t budget = 64000000;
    for (py::ssize_t i = 0; i < count; i += 3) {
        const float* p[3];
        for (int j = 0; j < 3; ++j) {
            int index = f[i+j];
            if (index < 0 || index >= n) throw std::invalid_argument("invalid face index");
            p[j] = v + 6 * index;
            for (int k = 0; k < 6; ++k)
                if (!(std::abs(p[j][k]) <= 1000000)) throw std::invalid_argument("invalid vertex");
        }
        const float *a=p[0], *b=p[1], *c=p[2];
        float bx=b[0]-a[0], by=b[1]-a[1], cx=c[0]-a[0], cy=c[1]-a[1];
        float det = bx*cy - by*cx;
        if (std::abs(det) < 1e-6f) continue;
        int x0 = std::max(0, int(std::floor(std::min({a[0],b[0],c[0]}))));
        int x1 = std::min(int(width)-1, int(std::ceil(std::max({a[0],b[0],c[0]}))));
        int y0 = std::max(0, int(std::floor(std::min({a[1],b[1],c[1]}))));
        int y1 = std::min(int(height)-1, int(std::ceil(std::max({a[1],b[1],c[1]}))));
        if (x1 < x0 || y1 < y0) continue;
        budget -= int64_t(x1-x0+1)*(y1-y0+1);
        if (budget < 0) throw std::invalid_argument("model too complex");
        for (int y = y0; y <= y1; ++y) {
            const float dy = float(y) + .5f - a[1];
            for (int x = x0; x <= x1; ++x) {
                const float dx = float(x) + .5f - a[0];
                float s=(dx*cy - dy*cx)/det, t=(dy*bx - dx*by)/det, r=1-s-t;
                if (s < 0 || t < 0 || r < 0) continue;
                auto mix = [=](int k) { return r*a[k] + s*b[k] + t*c[k]; };
                auto pixel = y*width + x;
                float z = mix(2);
                if (z >= zmap[pixel]) continue;
                const float u=mix(3), w=mix(4);
                int tx=std::clamp(int((u-std::floor(u))*float(tw)), 0, int(tw)-1);
                int ty=std::clamp(int((w-std::floor(w))*float(th)), 0, int(th)-1);
                const uint8_t* sample = tex + (ty*tw + tx)*4;
                float alpha = opacity * float(sample[3]) / 255.f;
                if (alpha < .05f) continue;
                float light=std::clamp(mix(5), .55f, 1.05f);
                auto* out=dst + pixel*4;
                float behind = float(out[3])/255.f * (1-alpha);
                for (int k=0; k<3; ++k)
                    out[k] = uint8_t(std::min(255.f, (sample[k]*light*alpha + out[k]*behind)/(alpha+behind)));
                out[3] = uint8_t(std::min(255.f, (alpha+behind)*255.f));
                zmap[pixel] = z;
            }
        }
    }
}
} // namespace

void bind_portrait(py::module_& module) {
    module.def("paint_layer", &paint_layer, py::arg("surface").noconvert(),
               py::arg("depth").noconvert(), py::arg("vertices").noconvert(),
               py::arg("indices").noconvert(), py::arg("texture").noconvert(), py::arg("opacity"));
}
