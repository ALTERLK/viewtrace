"""Reduce a completed capture directory to portable evaluation evidence."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

import numpy as np
from PIL import Image

from .run import ROOT, read_cases
from .summarize import load, paired


def key(row, frame):
    return f"{row['id']}_{row['mode']}_{frame['frame']}.bin"


def observations(r):
    for step in r["steps"]:
        yield step
        if "confirmation" in step:
            yield step["confirmation"]


def package(source, output):
    rows = load(source / "runs.jsonl")
    manifest = json.loads((source / "manifest.json").read_text())
    cfg = ROOT / "cases/quests.json"
    if hashlib.sha256(cfg.read_bytes()).hexdigest() != manifest["cases_sha256"]:
        raise ValueError("cannot package results from another case set")
    pairs = list(paired(rows, read_cases(cfg, manifest["split"])))
    if (source / "interruptions.jsonl").exists():
        raise ValueError("inspect and disclose interruptions before packaging")
    output.mkdir(parents=True, exist_ok=True)
    for name in (
        "runs.jsonl",
        "manifest.json",
        "summary.json",
        "actors.json",
        "paired.csv",
        "engine_replay.json",
    ):
        shutil.copyfile(source / name, output / name)
    counter = 0
    # ZIP entries are raw single-channel row-major 768x448 stencils. Fixed
    # metadata keeps the bundle portable, without user paths or desktop imagery.
    with zipfile.ZipFile(output / "stencils.zip", "w") as z:
        for a, b in pairs:
            for row in (a, b):
                base = source / "frames" / row["id"] / row["mode"]
                for frame in observations(row):
                    name = frame["frame"]
                    with Image.open(base / f"{name}.png") as im:
                        ids = np.asarray(im)
                        if ids.shape != (448, 768) or ids.dtype != np.uint8:
                            raise ValueError("wrong stencil type")
                        pixels = ids.tobytes()
                    if hashlib.sha256(pixels).hexdigest() != frame["mask_sha256"]:
                        raise ValueError("mask hash mismatch")
                    if (
                        hashlib.sha256((base / f"{name}.jpg").read_bytes()).hexdigest()
                        != frame["jpeg_sha256"]
                    ):
                        raise ValueError("capture hash mismatch")
                    z.writestr(
                        zipfile.ZipInfo(key(row, frame)),
                        pixels,
                        compress_type=zipfile.ZIP_DEFLATED,
                        compresslevel=6,
                    )
                    counter += 1
    print("checked RGB and stencil hashes", counter)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    package(args.source, args.output)
