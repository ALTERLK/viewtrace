"""Engine instance masks are available only to the referee."""

import numpy as np

from .scene import PALETTE
from .engine import EngineError

TABLE = np.zeros(1 << 24, dtype=np.uint8)
for i, (r, g, b) in PALETTE.items():
    TABLE[(r << 16) + (g << 8) + b] = i


def indices(labels):
    r, g, b = labels.transpose(2, 0, 1)
    codes = (r.astype(np.uint32) << 16) | (g.astype(np.uint32) << 8) | b
    ids = TABLE[codes]
    if np.count_nonzero((ids == 0) & (codes != 0)) > 0.01 * ids.size:
        raise EngineError("unexpected stencil colours")
    return ids


def inspect(ids, targets, rules):
    counts = np.bincount(ids.ravel(), minlength=256)
    matches = [rules.measure(ids, i) for i in targets if counts[i]]
    return sorted(matches, key=lambda m: (m["verdict"] != "pass", -m["pixels"]))


def verdict(first, second):
    accepted = {m["actor_id"] for m in first if m["verdict"] == "pass"}
    confirmed = {m["actor_id"] for m in second if m["verdict"] == "pass"}
    if accepted & confirmed:
        return "pass"
    if accepted:
        return "not_stable"
    return first[0]["verdict"] if first else "not_visible"
