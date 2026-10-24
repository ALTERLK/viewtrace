"""Build a single-file, offline inspector from *actual* model-input JPEGs.

Run with 'python tools/inspector.py runs/test docs/inspect.html'.
Replace --sample to curate a different set of paired cases. No game assets,
external web resources or browser libraries are required.
"""

import argparse
import base64
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

TEMPLATE = Path(__file__).with_name("inspector.html")
NOUN = {
    "Car": "Car",
    "Street_Sign": "Street name sign",
    "Stop_Sign": "Stop sign",
    "Bench": "Bench",
    "Garden_Chair": "Outdoor chair",
    "Basketball_Hoop": "Basketball hoop",
    "bin": "Bin",
}


def read_rows(path):
    pairs = defaultdict(dict)
    for line in (path / "runs.jsonl").read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        if row["mode"] in pairs[row["id"]]:
            raise ValueError("duplicate run")
        pairs[row["id"]][row["mode"]] = row
    return {k: v for k, v in pairs.items() if set(v) == {"step", "ray"}}


def default_cases(pairs):
    def p(r):
        return r["outcome"] == "pass"

    def submitted(r):
        return r["steps"][-1]["action"]["kind"] == "shutter"

    rows = list(pairs.items())
    result = []

    def add(predicate):
        for k, v in rows:
            if k not in result and predicate(v["step"], v["ray"]):
                result.append(k)
                return

    add(
        lambda a, b: (
            p(b) and not p(a) and a["category"] in ("Stop_Sign", "Car", "Basketball_Hoop")
        )
    )
    add(lambda a, b: p(a) and p(b) and b["category"] == "Stop_Sign" and len(b["steps"]) == 3)
    add(lambda a, b: submitted(b) and not p(b))
    add(lambda a, b: p(a) and not p(b))
    add(lambda a, b: not p(a) and not p(b) and not submitted(a) and not submitted(b))
    return result


def assemble(source, destination, sample, notes=None):
    pairs = read_rows(source)
    captions = json.loads(notes.read_text(encoding="utf8")) if notes else {}
    chosen = sample or list(captions) or default_cases(pairs)
    scenarios = []
    images = {}
    for key in chosen:
        group = pairs[key]
        for mode, r in group.items():
            for s in r["steps"]:
                jpg = (source / "frames" / key / mode / (s["frame"] + ".jpg")).read_bytes()
                if sha256(jpg).hexdigest() != s["jpeg_sha256"]:
                    raise ValueError("input JPEG changed")
                images[s["jpeg_sha256"]] = base64.b64encode(jpg).decode("ascii")
        scenarios.append(
            {
                "name": NOUN[group["ray"]["category"]],
                "key": key,
                "pair": group,
                "note": captions.get(key, ""),
            }
        )
    assert scenarios
    payload = json.dumps(
        {"cases": scenarios, "images": images}, separators=(",", ":"), ensure_ascii=True
    )
    html = TEMPLATE.read_text(encoding="utf8").replace(
        "__EVIDENCE__", payload.replace("<", r"\u003c")
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(html, encoding="utf8", newline="\n")
    print(chosen, len(images), "frames", destination.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--sample", nargs="+")
    parser.add_argument(
        "--notes", type=Path, help="optional JSON with one note per selected case ID"
    )
    args = parser.parse_args()
    assemble(args.source, args.destination, args.sample, args.notes)
