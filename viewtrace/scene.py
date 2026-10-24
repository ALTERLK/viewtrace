"""Privileged test fixture. Nothing in this module is an input to the policy."""

import json
from pathlib import Path
import math
import numpy as np

from .audit import PATTERN, assign
from .engine import angles, xyz, EngineError

PALETTE = {
    int(i): tuple(json.loads(rgb))
    for i, rgb in (
        s.split(None, 1)
        for s in Path(__file__).with_name("seg_rgbs.txt").read_text().splitlines()
        if s
    )
}
NAMES = {
    "Car": "car",
    "Street_Sign": "green street name sign",
    "Stop_Sign": "stop sign",
    "Bench": "park bench",
    "bin": "outdoor rubbish bin",
    "Basketball_Hoop": "basketball hoop",
    "Garden_Chair": "outdoor chair",
}


def inventory(e):
    actors = sorted(a for a in e.call("simListSceneObjects", ".*") if PATTERN.fullmatch(a))
    if len(actors) != 178 or len({a.lower() for a in actors}) != len(actors):
        raise EngineError("unexpected AirSimNH actor inventory")
    if not e.label(".*", 0, True):
        raise EngineError("could not reset mesh stencils")
    items = {}
    for i, actor in enumerate(actors, 1):
        cat = PATTERN.fullmatch(actor).group(1)
        assign(e, actor, i)
        p = e.call("simGetObjectPose", actor)
        items[actor] = {
            "id": i,
            "category": cat,
            "position": xyz(p["position"]),
            "yaw": angles(p["orientation"])[0],
        }
    return items


def wrap(delta):
    return (delta + 180) % 360 - 180


def capture_at(e, pos, yaw, pitch, previous=-1, attempts=5):
    """Require fresh, pose-matched observations. Flush the first render after a cut."""
    e.move(pos, yaw, pitch)
    for attempt in range(attempts):
        f = e.capture()
        if (
            attempt
            and f.stamp > previous
            and math.dist(f.pos, pos) < 0.03
            and abs(wrap(f.yaw - yaw)) < 0.12
            and abs(f.pitch - pitch) < 0.12
        ):
            return f, attempt + 1
        previous = max(previous, f.stamp)
    raise EngineError("stale camera or pose mismatch")


def target_mask(labels, ident):
    r, g, b = PALETTE[ident]
    return (labels[:, :, 0] == r) & (labels[:, :, 1] == g) & (labels[:, :, 2] == b)


def bbox(mask):
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    return [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
