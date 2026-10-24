#include "quest.hpp"
#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C" __attribute__((visibility("default")))
#endif

EXPORT int vt_measure(const std::uint8_t *image, int size, int target, double *out) {
    if (!image || !out || size != vt::Width * vt::Height || target < 1 || target > 255)
        return int(vt::Verdict::InvalidFrame);
    const auto m = vt::measure(image, static_cast<std::uint8_t>(target));
    out[0] = m.count;
    out[1] = m.yaw;
    out[2] = m.pitch;
    out[3] = m.left;
    out[4] = m.top;
    out[5] = m.right;
    out[6] = m.bottom;
    return int(vt::judge(m));
}
EXPORT int vt_aim(double cx, double cy, double pitch, int fixedStep, double *out) {
    if (!out || !(cx >= 0 && cx <= 1 && cy >= 0 && cy <= 1 && pitch >= -85 && pitch <= 85))
        return -1;
    const auto a = vt::aim(cx, cy, pitch, fixedStep != 0);
    out[0] = a.yaw;
    out[1] = a.pitch;
    return a.shoot ? 1 : 0;
}
