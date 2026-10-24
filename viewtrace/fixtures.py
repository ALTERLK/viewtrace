"""Regenerate the paired test starts from the 80 surveyed reference poses."""

import argparse
import json
from pathlib import Path
import random

from .run import ROOT
from .scene import wrap

DEV_COUNTS = {
    "Basketball_Hoop": 1,
    "Stop_Sign": 2,
    "Street_Sign": 2,
    "bin": 2,
    "Bench": 3,
    "Garden_Chair": 3,
    "Car": 3,
}
# Reserve the initial smoke-test actors before the per-class draw.
RESERVED = frozenset({158, 165, 170, 159})


def generate(references, actors, seed=473):
    rng = random.Random(seed)
    development = set(RESERVED)
    for category, quota in DEV_COUNTS.items():
        group = {actors[r["anchor"]]["id"] for r in references if r["category"] == category}
        choices = sorted(group - development)
        rng.shuffle(choices)
        need = quota - len(group & development)
        if need < 0 or need > len(choices):
            raise ValueError("insufficient references for split")
        development.update(choices[:need])

    cases = []
    for ref in references:
        actor = actors[ref["anchor"]]
        if actor["category"] != ref["category"]:
            raise ValueError("reference class changed")
        i = actor["id"]
        split = "dev" if i in development else "test"
        for k, direction in enumerate((-1, 1, -1, 1)):
            band = (13.0, 33.0) if k < 2 else (53.0, 79.0)
            yaw = wrap(ref["yaw"] + direction * rng.uniform(*band))
            pitch = ref["pitch"] + rng.uniform(-10, 10)
            cases.append(
                {
                    "id": f"{split[0]}{i:03d}-{k}",
                    "split": split,
                    "anchor": ref["anchor"],
                    "category": ref["category"],
                    "regime": "near" if k < 2 else "wide",
                    "pos": ref["pos"],
                    "yaw": round(yaw, 4),
                    "pitch": round(pitch, 4),
                }
            )
    rng.shuffle(cases)
    return cases


def encoded_cases(cases):
    # Match the published Windows fixture byte for byte on every platform.
    return (json.dumps(cases, indent=1) + "\n").replace("\n", "\r\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--actors", type=Path, default=ROOT / "results/test/actors.json")
    parser.add_argument("--out", type=Path, help="by default compare with the published fixture")
    args = parser.parse_args()
    refs = json.loads((ROOT / "cases/references.json").read_text())
    actors = json.loads(args.actors.read_text())
    data = encoded_cases(generate(refs, actors))
    if args.out is None:
        if (ROOT / "cases/quests.json").read_bytes() != data:
            raise SystemExit("camera starts changed")
        print("Rebuilt all 320 camera starts byte for byte.")
    else:
        args.out.write_bytes(data)


if __name__ == "__main__":
    main()
