"""Replay recorded actions without model calls, either on disk or back in UE."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from .agent import Controller, InvalidPrediction, parse
from .engine import Engine, EngineError
from .native import Rules
from .referee import indices, inspect, verdict
from .run import BUDGET, ROOT, read_cases, same_camera
from .scene import capture_at, inventory, wrap
from .summarize import load


def require(ok, message):
    if not ok:
        raise ValueError(message)


def same_action(expected, recorded):
    """Allow cross-platform libm rounding only for the commanded camera angles."""
    if expected.keys() != recorded.keys() or expected["kind"] != recorded["kind"]:
        return False
    return all(
        abs(expected[k] - recorded[k]) <= 1e-8
        if k in {"yaw", "pitch"}
        else expected[k] == recorded[k]
        for k in expected
    )


def check_files(folder, rec, targets, rules):
    key = rec["frame"]
    require(str(key) in ("0", "1", "2", "3", "confirm"), "bad frame key")
    jpg = (folder / f"{key}.jpg").read_bytes()
    require(hashlib.sha256(jpg).hexdigest() == rec["jpeg_sha256"], "RGB frame changed")
    with Image.open(folder / f"{key}.png") as im:
        ids = np.asarray(im)
    require(hashlib.sha256(ids.tobytes()).hexdigest() == rec["mask_sha256"], "stencil changed")
    observed = inspect(ids, targets, rules)
    require(rec["observed"] == observed, "mask and logged outcome differ")
    return observed


def check_trace(case, rec, rules, items, folder=None, ue=None):
    """No model inference. A live replay checks the action trace, not pixels."""
    mode = rec["mode"]
    require(case["id"] == rec["id"] and mode in ("ray", "step"), "bad trial")
    require(1 <= len(rec["steps"]) <= BUDGET, "bad step count")
    targets = [v["id"] for v in items.values() if v["category"] == case["category"]]
    yaw, pitch = case["yaw"], case["pitch"]
    ctl = Controller(rules, mode, yaw, pitch)
    last_stamp = -1
    final = None
    actions = []
    for i, s in enumerate(rec["steps"]):
        require(final is None, "unexpected step after terminal state")
        require(s["frame"] == str(i) and s["stamp"] > last_stamp, "stale trace")
        last_stamp = s["stamp"]
        require(
            abs(wrap(s["yaw"] - yaw)) < 0.12 and abs(s["pitch"] - pitch) < 0.12, "unexpected pose"
        )
        try:
            box = parse(s["raw"])
            require(box == s["box"], "logged box mismatch")
            action = ctl.decide(box, s["yaw"], s["pitch"], i == BUDGET - 1)
        except InvalidPrediction:
            action = {"kind": "parse_error"}
        require(same_action(action, s["action"]), "recorded action changed")
        first = s["observed"]
        if folder is not None:
            first = check_files(folder, s, targets, rules)
        if ue is not None:
            f, _ = capture_at(ue, case["pos"], yaw, pitch)
            first = inspect(indices(f.labels), targets, rules)
        actions.append(action["kind"])
        if action["kind"] in ("search", "aim"):
            yaw, pitch = action["yaw"], action["pitch"]
        elif action["kind"] == "shutter":
            c = s["confirmation"]
            require(
                c["stamp"] > s["stamp"]
                and c["label_stamp"] > s["label_stamp"]
                and abs(wrap(c["yaw"] - s["yaw"])) < 0.12
                and abs(c["pitch"] - s["pitch"]) < 0.12,
                "confirmation stale or mismatched",
            )
            second = c["observed"]
            if folder is not None:
                second = check_files(folder, c, targets, rules)
            if ue is not None:
                other = ue.capture()
                if not same_camera(f, other):
                    raise EngineError("replay frame mismatch")
                second = inspect(indices(other.labels), targets, rules)
            final = verdict(first, second)
        else:
            final = action["kind"]
    require(final is not None, "incomplete trace")
    if ue is None:
        require(final == rec["outcome"], "terminal outcome mismatch")
    return {
        "id": case["id"],
        "mode": mode,
        "outcome": rec["outcome"],
        "replay": final,
        "match": final == rec["outcome"],
        "actions": actions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--live", action="store_true", help="rerun camera actions in UE")
    parser.add_argument(
        "--frames", action="store_true", help="also inspect full local image/stencil archive"
    )
    parser.add_argument(
        "--failed-shutters", action="store_true", help="only rejected submissions"
    )
    parser.add_argument("--case", help="a specific case ID")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    d = args.directory
    manifest = json.loads((d / "manifest.json").read_text())
    cfg = ROOT / "cases/quests.json"
    require(
        hashlib.sha256(cfg.read_bytes()).hexdigest() == manifest["cases_sha256"],
        "case set changed",
    )
    cases = {r["id"]: r for r in read_cases(cfg, manifest["split"])}
    rows = load(d / "runs.jsonl")
    if args.failed_shutters:
        rows = [
            r
            for r in rows
            if r["steps"][-1]["action"]["kind"] == "shutter" and r["outcome"] != "pass"
        ]
    if args.case:
        rows = [r for r in rows if r["id"] == args.case]
    require(len(rows) > 0, "no matching rows")
    rules = Rules()
    items = json.loads((d / "actors.json").read_text())
    results = []
    ue = Engine() if args.live else None
    try:
        if ue:
            current = inventory(ue)
            require(
                {k: v["id"] for k, v in current.items()}
                == {k: v["id"] for k, v in items.items()},
                "map inventory changed",
            )
        for r in rows:
            folder = d / "frames" / r["id"] / r["mode"] if args.frames else None
            results.append(check_trace(cases[r["id"]], r, rules, items, folder, ue))
    finally:
        if ue:
            ue.sock.close()
    if args.out:
        args.out.write_text(json.dumps(results, indent=1) + "\n")
    print(len(results), "traces", Counter((r["outcome"], r["replay"]) for r in results))
    if not all(r["match"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
