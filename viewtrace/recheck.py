"""Revisit every submitted camera pose in a new pass through the live scene.

Unlike sequence replay this jumps straight to the saved shutter pose, including
accepted shots as positive controls. Record both new masks for offline review.
No model calls or original mask pixels are used in the new measurements.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import zipfile

from .engine import Engine, EngineError
from .native import Rules
from .referee import indices, inspect, verdict
from .run import ROOT, read_cases, same_camera
from .scene import capture_at, inventory
from .summarize import load, paired


def select_shots(rows):
    return [r for r in rows if r["steps"][-1]["action"]["kind"] == "shutter"]


def sample(frame, archive, key, targets, rules):
    ids = indices(frame.labels)
    data = ids.tobytes()
    archive.writestr(zipfile.ZipInfo(key), data, compress_type=zipfile.ZIP_DEFLATED)
    return {
        "frame": key,
        "stamp": frame.stamp,
        "label_stamp": frame.label_stamp,
        "yaw": frame.yaw,
        "pitch": frame.pitch,
        "pos": frame.pos,
        "mask_sha256": hashlib.sha256(data).hexdigest(),
        "observed": inspect(ids, targets, rules),
    }


def revisit(ue, rules, items, case, row, archive):
    shutter = row["steps"][-1]
    first, _ = capture_at(ue, case["pos"], shutter["yaw"], shutter["pitch"])
    second = ue.capture()
    if not same_camera(first, second):
        raise EngineError("stale or moving camera on revisit")
    targets = [v["id"] for v in items.values() if v["category"] == case["category"]]
    pair = [
        sample(f, archive, f"{row['id']}_{row['mode']}_{i}.bin", targets, rules)
        for i, f in enumerate((first, second))
    ]
    return {
        "id": row["id"],
        "mode": row["mode"],
        "original": row["outcome"],
        "revisited": verdict(pair[0]["observed"], pair[1]["observed"]),
        "frames": pair,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = load(args.directory / "runs.jsonl")
    cases = read_cases(ROOT / "cases/quests.json", "test")
    list(paired(rows, cases))
    fixtures = {c["id"]: c for c in cases}
    recorded = json.loads((args.directory / "actors.json").read_text())
    shots = select_shots(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    summary = Counter()
    rules = Rules()
    with Engine() as ue:
        items = inventory(ue)
        if {k: v["id"] for k, v in items.items()} != {k: v["id"] for k, v in recorded.items()}:
            raise EngineError("actor inventory changed")
        with (
            zipfile.ZipFile(args.out / "recheck.zip", "x") as archive,
            (args.out / "recheck.jsonl").open("x", encoding="utf-8") as stream,
        ):
            for i, row in enumerate(shots, start=1):
                result = revisit(ue, rules, items, fixtures[row["id"]], row, archive)
                stream.write(json.dumps(result, separators=(",", ":")) + "\n")
                summary[result["original"], result["revisited"]] += 1
                if i % 50 == 0 or i == len(shots):
                    print(i, "/", len(shots), summary, flush=True)


if __name__ == "__main__":
    main()
