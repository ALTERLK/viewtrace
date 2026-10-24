"""Check that all anchor shots are solvable by the independent engine rules."""

import argparse
import json
from pathlib import Path

from .engine import Engine
from .native import Rules
from .referee import indices
from .run import ROOT, same_camera
from .scene import capture_at, inventory


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    refs = json.loads((ROOT / "cases/references.json").read_text())
    rules = Rules()
    out = []
    with Engine() as e:
        items = inventory(e)
        for r in refs:
            f, _ = capture_at(e, r["pos"], r["yaw"], r["pitch"])
            other = e.capture()
            tid = items[r["anchor"]]["id"]
            pair = [rules.measure(indices(g.labels), tid) for g in (f, other)]
            valid = same_camera(f, other) and all(m["verdict"] == "pass" for m in pair)
            out.append({"anchor": r["anchor"], "valid": valid, "frames": pair})
            if not valid:
                print("invalid", r["anchor"], pair)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(out, indent=1), encoding="utf8")
    print("reference positions", sum(x["valid"] for x in out), "/", len(out))
    if not out or not all(x["valid"] for x in out):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
