"""Descriptive stress checks on the same actions. No extra model calls."""

import argparse
from collections import Counter
import json
from pathlib import Path

from .summarize import load


def accepted(step, horiz, vert, area=360):
    if step["action"]["kind"] != "shutter":
        return False

    def eligible(cam):
        return {
            x["actor_id"]
            for x in cam["observed"]
            if x["pixels"] >= area
            and abs(x["yaw_error"]) <= horiz
            and abs(x["pitch_error"]) <= vert
        }

    return bool(eligible(step) & eligible(step["confirmation"]))


def split_failure(r):
    """Return an observable symptom rather than assuming what the model thought."""
    if r["outcome"] == "pass":
        return "pass"
    if r["outcome"] == "parse_error":
        return "invalid response"
    final = r["steps"][-1]
    if final["action"]["kind"] == "shutter":
        return "rejected shutter"
    if r["outcome"] == "budget":
        return "no action budget left"
    if any(x["pixels"] >= 360 for s in r["steps"] for x in s["observed"]):
        return "search ended despite qualifying area"
    return "no qualifying area during search"


def diagnose(rows, actors):
    out = {}
    for mode in ("step", "ray"):
        group = [r for r in rows if r["mode"] == mode]
        shots = [r for r in group if r["steps"][-1]["action"]["kind"] == "shutter"]
        counts = Counter(split_failure(r) for r in group)
        # The acceptance thresholds change, but the bot is never re-run.
        check = {}
        for h, v in ((4, 6), (5.5, 8), (7, 10)):
            check[f"{h}/{v}"] = sum(accepted(r["steps"][-1], h, v) for r in shots)
        anchored = 0
        for r in shots:
            goal = actors[r["anchor"]]["id"]
            s = r["steps"][-1]
            if all(
                any(a["actor_id"] == goal and a["verdict"] == "pass" for a in f["observed"])
                for f in (s, s["confirmation"])
            ):
                anchored += 1
        out[mode] = {
            "attempts": len(group),
            "submissions": len(shots),
            "failure_breakdown": dict(counts),
            "tolerance_regrade": check,
            "strict_anchor_success": anchored,
        }
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    d = args.directory
    report = diagnose(load(d / "runs.jsonl"), json.loads((d / "actors.json").read_text()))
    (d / "diagnostics.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
