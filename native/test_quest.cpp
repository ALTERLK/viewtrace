#include "quest.hpp"
#include <cassert>
#include <cstdio>

int main() {
    using namespace vt;
    static std::uint8_t img[Width * Height]{};
    auto measureCurrent = [&] { return measure(img, 12); };
    assert(judge(measureCurrent()) == Verdict::NotVisible);
    auto box = [&](int n, int x0, int y0) {
        std::fill(img, img + Width * Height, std::uint8_t{0});
        for (int i = 0; i < n; ++i)
            img[(y0 + i / 20) * Width + x0 + i % 20] = 12;
    };
    box(359, 374, 215);
    assert(judge(measureCurrent()) == Verdict::TooSmall);
    box(360, 374, 215);
    assert(judge(measureCurrent()) == Verdict::Success);
    assert(measureCurrent().yaw == 0. && measureCurrent().pitch == 0.);
    assert(judge(measure(img, 13)) == Verdict::NotVisible);
    box(420, 10, 210);
    assert(judge(measureCurrent()) == Verdict::OffCentre);
    assert(measureCurrent().yaw < 0.);
    box(400, 380, 380);
    assert(measureCurrent().pitch < 0.);
    assert(judge(measureCurrent()) == Verdict::OffCentre);
    for (double p : {-20., 0., 25.}) {
        assert(aim(.5, .5, p, false).shoot);
        assert(std::abs(aim(.1, .5, p, false).yaw + aim(.9, .5, p, false).yaw) < 1e-7);
        assert(aim(.9, .5, p, true).yaw == 10.);
        assert(aim(.5, .2, p, false).pitch > 0.);
    }
    assert(std::abs(aim(1., .5, 0., false).yaw - 41.) < 1e-8);
    std::puts("Camera geometry and quest boundaries passed");
}
