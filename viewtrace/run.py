"""Run paired trials with independent verification and a replayable JSONL trace."""

import argparse
import collections
import hashlib
import io
import json
import math
from pathlib import Path
import time

from PIL import Image

from .agent import Controller, InvalidPrediction, LocalVLM, parse
from .engine import Engine, EngineError
from .native import Rules
from .referee import indices, inspect, verdict
from .scene import NAMES, capture_at, inventory, wrap

ROOT = Path(__file__).resolve().parents[1]
BUDGET = 4


def jpeg(rgb):
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="JPEG", quality=93, subsampling=0)
    return buf.getvalue()


def artifacts(folder, key, f, ids, data):
    (folder / f"{key}.jpg").write_bytes(data)
    Image.fromarray(ids).save(folder / f"{key}.png", compress_level=1)
    return dict(
        frame=key,
        jpeg_sha256=hashlib.sha256(data).hexdigest(),
        mask_sha256=hashlib.sha256(ids.tobytes()).hexdigest(),
        stamp=f.stamp,
        label_stamp=f.label_stamp,
        yaw=f.yaw,
        pitch=f.pitch,
    )


def same_camera(f, other):
    return (
        other.stamp > f.stamp
        and other.label_stamp > f.label_stamp
        and math.dist(f.pos, other.pos) < 0.03
        and abs(wrap(other.yaw - f.yaw)) < 0.12
        and abs(other.pitch - f.pitch) < 0.12
    )


def trial(ue, model, rules, items, folder, case, mode):
    folder.mkdir(exist_ok=True, parents=True)
    yaw, pitch = case["yaw"], case["pitch"]
    agent = Controller(rules, mode, yaw, pitch)
    noun = NAMES[case["category"]]
    targets = [v["id"] for v in items.values() if v["category"] == case["category"]]
    previous = -1
    steps = []
    cause = "budget"
    t = time.perf_counter()
    for k in range(BUDGET):
        start = time.perf_counter()
        f, takes = capture_at(ue, case["pos"], yaw, pitch, previous)
        capture_ms = round(1000 * (time.perf_counter() - start), 2)
        previous = f.stamp
        data = jpeg(f.rgb)
        raw, latency, tokens = model.infer(data, noun)
        try:
            box = parse(raw)
            act = agent.decide(box, f.yaw, f.pitch, k == BUDGET - 1)
        except InvalidPrediction:
            act = {"kind": "parse_error"}
            box = None
        # Only after choosing an action may we label the state for the audit.
        ids = indices(f.labels)
        metas = inspect(ids, targets, rules)
        rec = artifacts(folder, str(k), f, ids, data)
        rec.update(
            raw=raw,
            box=box,
            action=act,
            observed=metas,
            captures=takes,
            model_ms=latency,
            capture_ms=capture_ms,
            tokens=tokens,
        )
        steps.append(rec)
        cause = act["kind"]
        if cause == "shutter":
            other = ue.capture()
            if not same_camera(f, other):
                raise EngineError("stale or moving shutter confirmation")
            ids2 = indices(other.labels)
            confirmation = inspect(ids2, targets, rules)
            rec["confirmation"] = artifacts(folder, "confirm", other, ids2, jpeg(other.rgb))
            rec["confirmation"]["observed"] = confirmation
            cause = verdict(metas, confirmation)
            break
        if cause in ("give_up", "budget", "parse_error"):
            break
        yaw, pitch = act["yaw"], act["pitch"]
    return dict(
        id=case["id"],
        mode=mode,
        anchor=case["anchor"],
        category=case["category"],
        regime=case["regime"],
        steps=steps,
        outcome=cause,
        elapsed_ms=round((time.perf_counter() - t) * 1000, 2),
    )


def read_cases(path, split):
    cases = json.loads(path.read_text(encoding="utf8"))
    ids = {r["id"] for r in cases}
    if len(ids) != len(cases) or any(not r["id"].replace("-", "").isalnum() for r in cases):
        raise ValueError("invalid or duplicate case ID")
    dev = {r["anchor"] for r in cases if r["split"] == "dev"}
    test = {r["anchor"] for r in cases if r["split"] == "test"}
    if not dev.isdisjoint(test):
        raise ValueError("dev/test anchor overlap")
    return [r for r in cases if r["split"] == split]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "cases/quests.json")
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--modes", nargs="+", choices=("step", "ray"), default=["step", "ray"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--rest",
        type=float,
        default=0.0,
        help="seconds of idle time between pairs outside timing",
    )
    args = parser.parse_args()
    path = args.out
    path.mkdir(exist_ok=True, parents=True)
    archive = path / "runs.jsonl"
    cases = read_cases(args.cases, args.split)[: args.limit]
    spec = {
        "cases_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        "split": args.split,
        "modes": args.modes,
        "budget": BUDGET,
        "limit": args.limit,
        "rest": args.rest,
    }
    manifest = path / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text()) != spec:
        raise ValueError("cannot mix run configurations")
    manifest.write_text(json.dumps(spec, indent=2))
    done = set()
    if archive.exists():
        for row in archive.read_text(encoding="utf8").splitlines():
            result = json.loads(row)
            done.add((result["id"], result["mode"]))
    rules = Rules()
    model = LocalVLM()
    counts = collections.defaultdict(collections.Counter)
    with Engine() as ue, archive.open("a", encoding="utf8") as stream:
        items = inventory(ue)
        (path / "actors.json").write_text(json.dumps(items, indent=1))
        # One warm-up outside scoring.
        frame, _ = capture_at(ue, [0.0, 0.0, -1.65], 0.0, 0.0)
        model.infer(jpeg(frame.rgb), "car")
        for i, case in enumerate(cases):
            if args.rest > 0 and any((case["id"], mode) not in done for mode in args.modes):
                time.sleep(args.rest)
            modes = args.modes if i % 2 == 0 else args.modes[::-1]
            for mode in modes:
                if (case["id"], mode) in done:
                    continue
                folder = path / "frames" / case["id"] / mode
                try:
                    result = trial(ue, model, rules, items, folder, case, mode)
                except (OSError, RuntimeError) as err:
                    with (path / "interruptions.jsonl").open("a", encoding="utf8") as events:
                        events.write(
                            json.dumps({"id": case["id"], "mode": mode, "error": str(err)}) + "\n"
                        )
                    raise
                stream.write(json.dumps(result, separators=(",", ":")) + "\n")
                stream.flush()
                counts[mode][result["outcome"]] += 1
            if i % 8 == 0 or i + 1 == len(cases):
                print(
                    f"{i + 1}/{len(cases)}", {k: dict(v) for k, v in counts.items()}, flush=True
                )


if __name__ == "__main__":
    main()
