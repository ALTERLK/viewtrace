"""Stencil replay must preserve IDs, timing, and the distinction between classes."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image
import pytest

from tools.masks import build_masks


def test_released_masks_match_every_decision_and_confirmation():
    """Check the files served by Pages, including the earlier of two shutters."""
    root = Path(__file__).resolve().parents[1]
    rows = (root / "results/test/runs.jsonl").read_text(encoding="utf8").splitlines()
    columns = {"step": 0, "ray": 768}
    published = root / "docs/masks"
    expected = set()
    for row in map(json.loads, rows):
        sheet = published / (row["id"] + ".png")
        expected.add(sheet)
        frames = list(row["steps"])
        if "confirmation" in frames[-1]:
            frames.append(frames[-1]["confirmation"])
        x = columns[row["mode"]]
        with Image.open(sheet) as image:
            assert image.mode == "P" and image.info["transparency"] == 0
            assert image.width == 1536 and image.height % 448 == 0
            assert image.height >= len(frames) * 448
            for i, frame in enumerate(frames):
                tile = image.crop((x, i * 448, x + 768, (i + 1) * 448))
                assert sha256(tile.tobytes()).hexdigest() == frame["mask_sha256"]
    assert set(published.glob("*.png")) == expected


def example(root):
    actors = {
        "Car_1": {"category": "Car", "id": 1},
        "Car_2": {"category": "Car", "id": 178},
        "Bench_1": {"category": "Bench", "id": 9},
    }
    (root / "actors.json").write_text(json.dumps(actors), encoding="utf8")
    files = {}

    def frame(mode, name, index):
        data = bytes([index]) + bytes(768 * 448 - 1)
        files[f"case-1_{mode}_{name}.bin"] = data
        return {"frame": name, "mask_sha256": sha256(data).hexdigest()}

    step = [frame("step", "0", 1)]
    ray = [frame("ray", "0", 9), frame("ray", "1", 178)]
    ray[-1]["confirmation"] = frame("ray", "confirm", 1)
    ray[-1]["action"] = {"kind": "shutter"}
    pair = {
        mode: {"id": "case-1", "mode": mode, "category": "Car", "steps": steps}
        for mode, steps in (("ray", ray), ("step", step))
    }
    return {"case-1": pair}, files


def archive(root, files):
    with ZipFile(root / "stencils.zip", "w", ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)


def test_indexed_sheet_round_trip(tmp_path):
    pairs, files = example(tmp_path)
    archive(tmp_path, files)
    sheets = build_masks(tmp_path, pairs)
    assert sheets == build_masks(tmp_path, pairs)
    with Image.open(BytesIO(sheets["case-1"])) as sheet:
        assert sheet.mode == "P" and sheet.size == (1536, 3 * 448)
        assert sheet.info["transparency"] == 0
        for x, mode in enumerate(("step", "ray")):
            for y, frame in enumerate(("0", "1", "confirm")):
                tile = sheet.crop((x * 768, y * 448, (x + 1) * 768, (y + 1) * 448))
                expected = files.get(f"case-1_{mode}_{frame}.bin", bytes(768 * 448))
                assert tile.tobytes() == expected
        rgba = sheet.convert("RGBA")
        car1, car2 = rgba.getpixel((0, 0)), rgba.getpixel((768, 448))
        bench = rgba.getpixel((768, 0))
        assert car1 != car2
        assert all(g > b > r and a == 255 for r, g, b, a in (car1, car2))
        assert bench[2] > bench[1] and bench[3] == 255
        assert rgba.getpixel((1, 0))[3] == 0


@pytest.mark.parametrize(
    "problem", ["missing", "unreferenced", "shape", "SHA-256", "unknown actor", "unsafe case"]
)
def test_bad_evidence_is_rejected(tmp_path, problem):
    pairs, files = example(tmp_path)
    name = "case-1_ray_confirm.bin"
    if problem == "missing":
        del files[name]
    elif problem == "unreferenced":
        files["orphan.bin"] = files[name]
    elif problem == "shape":
        files[name] = files[name][:-1]
    elif problem == "SHA-256":
        files[name] = bytes(768 * 448)
    elif problem == "unknown actor":
        files[name] = bytes([222]) * (768 * 448)
        confirm = pairs["case-1"]["ray"]["steps"][-1]["confirmation"]
        confirm["mask_sha256"] = sha256(files[name]).hexdigest()
    elif problem == "unsafe case":
        pairs["../case"] = pairs.pop("case-1")
    archive(tmp_path, files)
    with pytest.raises(ValueError, match=problem):
        build_masks(tmp_path, pairs)
