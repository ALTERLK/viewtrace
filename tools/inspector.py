"""Build an offline inspector from saved model inputs and optional engine masks.

Run with 'python tools/inspector.py runs/test docs/inspect.html'.
Use --archive docs/inspect.html with results/test to rebuild from saved images.
Add --web docs/index.html to emit a second page with on-demand JPEGs.
Add --all-pairs to replay the full paired log using stencils.zip and actors.json.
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


def read_rows(path, *, require_complete=False):
    pairs = defaultdict(dict)
    for line in (path / "runs.jsonl").read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        if row["mode"] in pairs[row["id"]]:
            raise ValueError("duplicate run")
        pairs[row["id"]][row["mode"]] = row
    paired = {k: v for k, v in pairs.items() if set(v) == {"step", "ray"}}
    if require_complete and (not paired or len(paired) != len(pairs)):
        raise ValueError("data replay requires both camera runs for every case")
    return paired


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


def archive_images(path):
    text = path.read_text(encoding="utf8")
    tag = '<script id="evidence" type="application/json">'
    return json.loads(text.split(tag, 1)[1].split("</script>", 1)[0])["images"]


def render(destination, evidence, offline):
    html = TEMPLATE.read_text(encoding="utf8")
    for key, extension in [("__STYLES__", ".css"), ("__PROGRAM__", ".js")]:
        html = html.replace(key, TEMPLATE.with_suffix(extension).read_text(encoding="utf8"))
    html = html.replace("__LIBRARY__", TEMPLATE.with_name("library.js").read_text(encoding="utf8"))
    html = html.replace("__IMAGE_POLICY__", "data:" if offline else "'self' data:")
    payload = json.dumps(evidence, separators=(",", ":"), ensure_ascii=True)
    html = html.replace("__EVIDENCE__", payload.replace("<", r"\u003c"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(html, encoding="utf8", newline="\n")


def assemble(source, destination, sample, notes=None, *, archive=None, web=None, all_pairs=False):
    if web and web.resolve() == destination.resolve():
        raise ValueError("web and offline outputs must differ")
    saved = archive_images(archive) if archive else None
    pairs = read_rows(source, require_complete=all_pairs)
    captions = json.loads(notes.read_text(encoding="utf8")) if notes else {}
    chosen = sample or list(captions) or default_cases(pairs)
    if len(set(chosen)) != len(chosen):
        raise ValueError("duplicate camera example")
    sheets = {}
    if all_pairs:
        # Preserve the stdlib-only path for single-run camera exports.
        if __package__:
            from .masks import build_masks
        else:
            from masks import build_masks

        sheets = build_masks(source, pairs)
    scenarios = []
    images = {}
    for key in chosen:
        group = pairs[key]
        for mode, r in group.items():
            for s in r["steps"]:
                if saved is not None:
                    jpg = base64.b64decode(saved[s["jpeg_sha256"]], validate=True)
                else:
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
                "original": True,
            }
        )
    for key in sorted(sheets.keys() - set(chosen)):
        group = pairs[key]
        scenarios.append(
            {
                "name": NOUN[group["ray"]["category"]],
                "key": key,
                "pair": group,
                "note": "",
                "original": False,
            }
        )
    assert scenarios
    summary = {"pairs": len(pairs)}
    for mode in ("step", "ray"):
        summary[mode] = sum(item[mode]["outcome"] == "pass" for item in pairs.values())
    evidence = {"cases": scenarios, "summary": summary, "masks": bool(sheets)}
    embedded = {"images": images}
    if sheets:
        embedded["sheets"] = {
            key: base64.b64encode(data).decode("ascii") for key, data in sheets.items()
        }
    render(destination, {**evidence, **embedded}, offline=True)
    if web:
        frames = web.parent / "frames"
        frames.mkdir(parents=True, exist_ok=True)
        for digest, encoded in images.items():
            (frames / (digest + ".jpg")).write_bytes(base64.b64decode(encoded))
        if sheets:
            folder = web.parent / "masks"
            folder.mkdir(parents=True, exist_ok=True)
            for key, png in sheets.items():
                (folder / (key + ".png")).write_bytes(png)
        render(web, evidence, offline=False)
    print(len(chosen), "camera pairs,", len(images), "JPEGs,", len(sheets), "mask sheets")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--sample", nargs="+")
    parser.add_argument(
        "--notes", type=Path, help="optional JSON with one note per selected case ID"
    )
    parser.add_argument("--archive", type=Path, help="read JPEGs from an offline inspector")
    parser.add_argument("--web", type=Path, help="also write HTML with sibling frames/ images")
    parser.add_argument("--all-pairs", action="store_true", help="include recorded engine masks")
    args = parser.parse_args()
    assemble(
        args.source,
        args.destination,
        args.sample,
        args.notes,
        archive=args.archive,
        web=args.web,
        all_pairs=args.all_pairs,
    )
