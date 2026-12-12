/* Based on CE Runtime Foundation - https://cerf.cx */
// Exercise the independent display helper without firmware or a window.
#include <cerfcore/core/cerf_emulator.h>
#include "lcd/plane_fetch.h"
#include "socs/adreno_a2xx_triangle_edges.h"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

using namespace cerfcore;

namespace {
void check(bool ok, const char* message) {
    if (!ok) {
        std::fprintf(stderr, "Lumia 800 graphics failure: %s\n", message);
        std::exit(EXIT_FAILURE);
    }
}

void plane(PlaneFetch& fetch, const PlaneLayout& layout, uint32_t width) {
    PlaneSource src;
    src.layout = layout;
    src.x = 3;
    src.y = 1;
    src.w = width;
    src.h = 7;
    src.frame_w = src.x + src.w + 2;
    src.frame_h = src.y + src.h;
    src.stride[0] = src.frame_w * layout.unit + 5;
    std::vector<uint8_t> pixels(src.stride[0] * src.frame_h);
    for (size_t i = 0; i < pixels.size(); ++i)
        pixels[i] = static_cast<uint8_t>(i * 19 + i / 13);

    PlaneFetch::Scratch scratch;
    std::vector<PlaneSample> out;
    fetch.Fetch(src, [&](uint32_t addr, uint8_t* row, uint32_t bytes) {
        check(addr + bytes <= pixels.size(), "row outside the source plane");
        std::memcpy(row, pixels.data() + addr, bytes);
    }, scratch, out);

    check(out.size() == src.w * src.h, "wrong plane size");
    for (uint32_t y = 0; y < src.h; ++y) {
        for (uint32_t x = 0; x < src.w; ++x) {
            const uint32_t px = x + src.x;
            const uint8_t* row = pixels.data() + (y + src.y) * src.stride[0];
            const uint8_t* p = row + (px >> layout.chroma_h) * layout.unit;
            const auto ref = PlaneFetch::Unpack(p, layout, px & layout.chroma_h);
            const auto s = out[y * src.w + x];
            check(s.c0 == ref.c0 && s.c1 == ref.c1 && s.c2 == ref.c2 && s.a == ref.a,
                  "interleaved pixels disagree with Unpack");
        }
    }
}

void layouts(PlaneFetch& fetch) {
    PlaneLayout l;
    l.unit = l.elements = 4;
    l.component = {0, 1, 2, 3};
    l.shift = {0, 8, 16, 24};
    l.bits.fill(8);
    l.pixel.fill(kPlaneEveryPixel);
    do {
        for (bool alpha : {false, true}) {
            l.alpha = alpha;
            for (uint32_t w : {1u, 7u, 31u, 480u}) plane(fetch, l, w);
        }
    } while (std::next_permutation(l.component.begin(), l.component.end()));
    // Similar four-byte layouts must still use their own masks and phases.
    l.component = {1, 0, 2, 3};
    std::swap(l.shift[1], l.shift[2]);
    plane(fetch, l, 31);
    std::swap(l.shift[1], l.shift[2]);
    l.bits[3] = 4;
    plane(fetch, l, 31);
    l.bits[3] = 8;
    l.chroma_h = 1;
    l.pixel[1] = 0;
    l.pixel[3] = 1;
    l.component[3] = 0;
    l.alpha = false;
    plane(fetch, l, 33);

    l.chroma_h = 0;
    l.pixel.fill(kPlaneEveryPixel);
    l.unit = 2;
    l.elements = 3;
    l.component = {1, 0, 2, 3};
    l.shift = {0, 5, 11, 0};
    l.bits = {5, 6, 5, 0};
    plane(fetch, l, 479);
}

void coverage() {
    using Edges = AdrenoA2xxTriangleEdges;
    for (double bias : {-0.5, 0.0, 0.0625, 0.5}) {
        for (double height : {1., 17., 65., 95.}) {
            std::array<Edges::Vertex, 3> points{{{bias, 0}, {96, 0}, {0, height}}};
            for (double sign : {1., -1.}) {
                const Edges edges(points, sign, (96 - bias) * height, false);
                for (int width : {1, 5, 9, 20, 96}) {
                    for (int y = 0; y <= 95; ++y) {
                        int l, r;
                        edges.RowSpan(y, 0, width, l, r);
                        check(0 <= l && l <= r && r <= width, "invalid span");
                        for (int x = 0; x < width; ++x) {
                            std::array<double, 3> weights{};
                            check(edges.Covers(x, y, weights) == (l <= x && x < r),
                                  "row disagrees with pixel coverage");
                        }
                    }
                }
                std::swap(points[0], points[1]);
            }
        }
    }
}

// Pixel centers on the shared diagonal belong to exactly one triangle.
void sharedEdge() {
    using Edges = AdrenoA2xxTriangleEdges;
    constexpr int side = 64;
    const Edges upper({{{0, 0}, {side, 0}, {0, side}}}, 1, side * side, false);
    const Edges lower({{{side, 0}, {side, side}, {0, side}}}, 1, side * side, false);
    for (int y = 0; y < side; ++y) {
        int l0, r0, l1, r1;
        upper.RowSpan(y, 0, side, l0, r0);
        lower.RowSpan(y, 0, side, l1, r1);
        check(l0 == 0 && r0 == l1 && r1 == side, "gap or overlap at a shared edge");
        check(r0 == side - 1 - y, "shared pixel assigned to wrong triangle");
    }
}
}  // namespace

int main(int argc, char** argv) {
    coverage();
    sharedEdge();
    CerfEmulator emu({}, argc, argv);
    emu.CreateAllServices();
    PlaneFetch fetch(emu);
    layouts(fetch);
    std::puts("Lumia 800 row coverage, plane layouts and subrectangles passed");
}
