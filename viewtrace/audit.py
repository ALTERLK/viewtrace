"""Regression for mixed-case segmentation IDs in the AirSimNH Windows build."""

import argparse
import json
from pathlib import Path
import re

from .engine import Engine, EngineError

PATTERN = re.compile(
    r"^(Car|Bench|Street_Sign|Stop_Sign|Basketball_Hoop|bin|Garden_Chair)_[0-9_]+$"
)


def read_label(engine, actor):
    # In 1.8.1 GetMeshStencilID lowercases only the engine's component name.
    # Keep the original spelling on writes and for pose queries.
    return engine.call("simGetSegmentationObjectID", actor.lower())


def assign(engine, actor, value=37):
    if not engine.label(actor, value) or read_label(engine, actor) != value:
        raise EngineError(f"mesh label did not round-trip for {actor}")


def audit(engine):
    actors = sorted(a for a in engine.call("simListSceneObjects", ".*") if PATTERN.fullmatch(a))
    if not actors or len(set(a.lower() for a in actors)) != len(actors):
        raise EngineError("empty or ambiguous map inventory")
    rows = []
    for name in actors:
        previous = read_label(engine, name)
        # Two distinct values prevent a pre-existing ID from hiding a no-op write.
        tests = []
        try:
            for value in [37, 91]:
                wrote = engine.label(name, value)
                raw = engine.call("simGetSegmentationObjectID", name)
                fixed = read_label(engine, name)
                tests.append([value, wrote, raw, fixed])
        finally:
            if previous >= 0:
                engine.label(name, previous)
        rows.append(
            dict(
                actor=name,
                tests=tests,
                raw_ok=all(ok and x == v for v, ok, x, _ in tests),
                fixed_ok=all(ok and y == v for v, ok, _, y in tests),
            )
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with Engine() as ue:
        result = audit(ue)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=1), encoding="utf8")
    for k in ("all", "mixed-case", "lowercase"):
        rows = [r for r in result if k == "all" or r["actor"].islower() == (k == "lowercase")]
        print(
            k,
            len(rows),
            "original",
            sum(r["raw_ok"] for r in rows),
            "adapter",
            sum(r["fixed_ok"] for r in rows),
        )
    if not all(row["fixed_ok"] for row in result):
        raise SystemExit("inspect actors that did not round-trip")
