"""Paired analysis. Resample anchor groups, not four correlated starts as i.i.d."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

import numpy as np

from .run import ROOT, read_cases


def load(path):
    return [
        json.loads(line) for line in path.read_text(encoding="utf8").splitlines() if line.strip()
    ]


def q(xs, p):
    return round(float(np.percentile(xs, p)), 1)


def paired(rows, cases):
    index = {}
    for r in rows:
        key = (r["id"], r["mode"])
        if key in index:
            raise ValueError(f"duplicate result {key}")
        index[key] = r
    expected = {(c["id"], m) for c in cases for m in ("step", "ray")}
    if not cases or set(index) != expected:
        raise ValueError(
            f"not paired: {len(expected - set(index))} missing, {len(set(index) - expected)} extra"
        )
    for case in cases:
        a, b = (index[(case["id"], m)] for m in ("step", "ray"))
        for r in (a, b):
            if any(r[k] != case[k] for k in ("anchor", "category", "regime")):
                raise ValueError("case metadata mismatch")
        yield a, b


def describe(group):
    times = [r["elapsed_ms"] for r in group]
    calls = [s["model_ms"] for r in group for s in r["steps"]]
    submitted = [r for r in group if r["steps"][-1]["action"]["kind"] == "shutter"]
    counts = Counter(r["outcome"] for r in group)
    return {
        "n": len(group),
        "passed": counts["pass"],
        "rate": round(100 * counts["pass"] / len(group), 2),
        "shutters": len(submitted),
        "rejected_shutters": len(submitted) - counts["pass"],
        "calls": len(calls),
        "median_ms": q(times, 50),
        "p95_ms": q(times, 95),
        "model_median_ms": q(calls, 50),
        "model_p95_ms": q(calls, 95),
        "outcomes": dict(counts),
    }


def compare(pairs):
    wins = losses = both = neither = 0
    clusters = defaultdict(list)
    for a, b in pairs:
        before = a["outcome"] == "pass"
        after = b["outcome"] == "pass"
        both += int(after and before)
        neither += int(not after and not before)
        wins += int(after and not before)
        losses += int(before and not after)
        clusters[a["anchor"]].append(int(after) - int(before))
    # Sample all starts of each selected anchor together, with replacement.
    block = np.array([[sum(seq), len(seq)] for seq in clusters.values()])
    rng = np.random.default_rng(41529)
    sample = block[rng.integers(len(block), size=(10000, len(block)))].sum(axis=1)
    diffs = 100 * sample[:, 0] / sample[:, 1]
    dt = [b["elapsed_ms"] - a["elapsed_ms"] for a, b in pairs]
    return {
        "both": both,
        "neither": neither,
        "ray_only": wins,
        "step_only": losses,
        "anchors": len(block),
        "delta_pp": round((wins - losses) * 100 / len(pairs), 2),
        "cluster_bootstrap_95_pp": [q(diffs, 2.5), q(diffs, 97.5)],
        "median_paired_time_diff_ms": q(dt, 50),
    }


def summarize(rows, cases):
    pairs = list(paired(rows, cases))
    result = {"comparison": compare(pairs)}
    for mode in ("step", "ray"):
        group = [r for r in rows if r["mode"] == mode]
        data = describe(group)
        for key in ("category", "regime"):
            data[key] = {
                v: describe([r for r in group if r[key] == v])
                for v in sorted({r[key] for r in group})
            }
        result[mode] = data
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--split", choices=["dev", "test"], default="test")
    args = parser.parse_args()
    d = args.directory
    rows = load(d / "runs.jsonl")
    cases = read_cases(ROOT / "cases/quests.json", args.split)
    report = summarize(rows, cases)
    (d / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    for k, v in report.items():
        print(k, {x: y for x, y in v.items() if x not in ["category", "regime"]})
    with (d / "paired.csv").open("w", newline="", encoding="utf8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "case",
                "anchor",
                "category",
                "start",
                "step",
                "ray",
                "step_ms",
                "ray_ms",
                "step_calls",
                "ray_calls",
            ]
        )
        for a, b in paired(rows, cases):
            writer.writerow(
                [
                    a["id"],
                    a["anchor"],
                    a["category"],
                    a["regime"],
                    a["outcome"],
                    b["outcome"],
                    a["elapsed_ms"],
                    b["elapsed_ms"],
                    len(a["steps"]),
                    len(b["steps"]),
                ]
            )


if __name__ == "__main__":
    main()
