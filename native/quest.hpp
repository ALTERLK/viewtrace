#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace vt {
// Camera constants match settings.json. All pixel coordinates are edge-relative.
constexpr double Rad = 3.14159265358979323846 / 180.0;
constexpr double HFov = 82.0;
constexpr double YawBand = 5.5;
constexpr double PitchBand = 8.0;
constexpr int MinPixels = 360;
constexpr int Width = 768;
constexpr int Height = 448;

// A shutter press is scored independently on engine instance stencils.
// No policy, model confidence or camera command can be used as evidence.
struct Measurement {
    int count;
    int left;
    int top;
    int right;
    int bottom;
    double yaw;
    double pitch;
};
enum class Verdict { Success, NotVisible, TooSmall, OffCentre, NotStable, InvalidFrame };

inline double azimuth(double cx) {
    return std::atan((cx / Width * 2 - 1) * std::tan(HFov * Rad * .5)) / Rad;
}
inline double elevation(double cy) {
    return std::atan((Height - cy * 2) / Width * std::tan(HFov * Rad * .5)) / Rad;
}
inline Measurement measure(const std::uint8_t *ids, std::uint8_t target) {
    long long mx = 0, my = 0;
    Measurement m{0, Width, Height, -1, -1, 0., 0.};
    for (int y = 0; y < Height; ++y) {
        for (int x = 0; x < Width; ++x) {
            if (ids[y * Width + x] != target)
                continue;
            ++m.count;
            mx += x;
            my += y;
            m.left = std::min(m.left, x);
            m.right = std::max(m.right, x);
            m.top = std::min(m.top, y);
            m.bottom = std::max(m.bottom, y);
        }
    }
    if (m.count) {
        m.yaw = azimuth(double(mx) / m.count + .5);
        m.pitch = elevation(double(my) / m.count + .5);
    }
    return m;
}
inline Verdict judge(const Measurement &m) {
    if (!m.count)
        return Verdict::NotVisible;
    if (m.count < MinPixels)
        return Verdict::TooSmall;
    return std::abs(m.yaw) <= YawBand && std::abs(m.pitch) <= PitchBand ? Verdict::Success
                                                                        : Verdict::OffCentre;
}

struct Move {
    double yaw, pitch;
    bool shoot;
};

// Cast a camera ray through the prediction. Rotate in world coordinates so a
// sloped view doesn't couple a large horizontal turn to an incorrect pitch.
inline Move aim(double cx, double cy, double pitch, bool fixedStep) {
    const double h = std::tan(HFov * .5 * Rad);
    const double right = (cx * 2 - 1) * h;
    const double up = (1 - cy * 2) * h * Height / Width;
    const double front = std::cos(pitch * Rad) - up * std::sin(pitch * Rad);
    const double vertical = std::sin(pitch * Rad) + up * std::cos(pitch * Rad);
    const double dy = std::atan2(right, front) / Rad;
    const double dp = std::atan2(vertical, std::hypot(front, right)) / Rad - pitch;
    if (std::abs(dy) <= YawBand && std::abs(dp) <= PitchBand)
        return {0., 0., true};
    if (!fixedStep)
        return {dy, dp, false};
    return {std::abs(dy) > YawBand ? std::copysign(10., dy) : 0.,
            std::abs(dp) > PitchBand ? std::copysign(10., dp) : 0., false};
}
} // namespace vt
