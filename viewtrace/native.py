"""Typed C ABI for the portable C++17 camera and mission rules."""

import ctypes as c
from pathlib import Path
import sys

import numpy as np

LIB = (
    Path(__file__).resolve().parents[1]
    / "build"
    / ("quest.dll" if sys.platform == "win32" else "quest.so")
)
CAUSES = ("pass", "not_visible", "too_small", "off_centre", "not_stable", "invalid_frame")


class Rules:
    def __init__(self):
        lib = c.CDLL(str(LIB))
        self._aim = lib.vt_aim
        self._aim.argtypes = [c.c_double] * 3 + [c.c_int, c.POINTER(c.c_double)]
        self._aim.restype = c.c_int
        self._measure = lib.vt_measure
        self._measure.argtypes = [c.c_void_p, c.c_int, c.c_int, c.POINTER(c.c_double)]
        self._measure.restype = c.c_int

    def aim(self, box, pitch, fixed):
        cx, cy = (box[0] + box[2]) / 2000, (box[1] + box[3]) / 2000
        out = (c.c_double * 2)()
        r = self._aim(cx, cy, pitch, int(fixed), out)
        if r < 0:
            raise ValueError("invalid camera inputs")
        return bool(r), out[0], out[1]

    def measure(self, ids, target):
        if ids.shape != (448, 768) or ids.dtype != np.uint8 or not ids.flags.c_contiguous:
            raise ValueError("expected a contiguous 768x448 uint8 stencil")
        out = (c.c_double * 7)()
        n = self._measure(ids.ctypes.data, ids.size, target, out)
        if n == 5:
            raise ValueError("invalid stencil id")
        return {
            "actor_id": target,
            "verdict": CAUSES[n],
            "pixels": int(out[0]),
            "yaw_error": round(out[1], 4),
            "pitch_error": round(out[2], 4),
            "bounds": [int(x) for x in out[3:]] if out[0] else None,
        }
