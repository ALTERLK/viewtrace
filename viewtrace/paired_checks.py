"""Descriptive checks for paired starts. Never change the primary comparison.

AirSim's scene is live, even when the requested camera pose is the same. Separate
the equality of the JPEG, the target stencils and the parsed response. Report
how many runs have already finished at each point in the four-decision trace.
"""

import argparse
from collections import Counter
import json
from pathlib import Path

from .run import BUDGET, ROOT, read_cases
from .summarize import load, paired


def completion_curve(rows):
    counts = Counter(len(r["steps"]) for r in rows if r["outcome"] == "pass")
    return [sum(counts[j] for j in range(1, k + 1)) for k in range(1, BUDGET + 1)]


def same_detection(a, b):
    if any(s["action"]["kind"] == "parse_error" for s in (a, b)):
        return "parse_error"
    if a["box"] is None and b["box"] is None:
        return "both_empty"
    if a["box"] is None or b["box"] is None:
        return "one_empty"
    return "equal_box" if a["box"] == b["box"] else "different_boxes"


def subset(items):
    result = {"pairs": len(items)}
    for j, name in enumerate(("step", "ray")):
        result[name] = sum(p[j]["outcome"] == "pass" for p in items)
    return result


def describe(pairs):
    observations = [(a["steps"][0], b["steps"][0]) for a, b in pairs]
    patterns = [same_detection(a, b) for a, b in observations]
    equal = [pair for pair, kind in zip(pairs, patterns) if kind in ("both_empty", "equal_box")]
    by_regime = {
        s: subset([pair for pair in pairs if pair[0]["regime"] == s])
        for s in sorted({a["regime"] for a, _ in pairs})
    }
    losses = {}
    for j, mode in enumerate(("step", "ray")):
        losses[mode] = dict(
            Counter(
                p[j]["outcome"]
                for p in pairs
                if p[j]["outcome"] != "pass" and p[1 - j]["outcome"] == "pass"
            )
        )
    return {
        "primary": subset(pairs),
        "by_start_offset": by_regime,
        "first_frame": {
            "identical_jpegs": sum(a["jpeg_sha256"] == b["jpeg_sha256"] for a, b in observations),
            "identical_stencils": sum(
                a["mask_sha256"] == b["mask_sha256"] for a, b in observations
            ),
            "response_pairs": dict(Counter(patterns)),
            "equal_valid_response_subset": subset(equal),
        },
        "cumulative_passes_by_decision": {
            name: completion_curve([p[j] for p in pairs])
            for j, name in enumerate(("step", "ray"))
        },
        "failure_when_other_passed": losses,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    d = parser.parse_args().directory
    pairs = list(paired(load(d / "runs.jsonl"), read_cases(ROOT / "cases/quests.json", "test")))
    results = describe(pairs)
    text = json.dumps(results, indent=2) + "\n"
    (d / "paired_checks.json").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
