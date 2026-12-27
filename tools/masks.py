"""Pack the recorded instance IDs into one lossless indexed PNG per paired run."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from PIL import Image

WIDTH, HEIGHT = 768, 448
MODES = ("step", "ray")


def _read_actors(source):
    actors = {}
    for actor in json.loads((source / "actors.json").read_text(encoding="utf8")).values():
        index = actor["id"]
        if type(index) is not int or not 1 <= index <= 255 or index in actors:
            raise ValueError(f"invalid or duplicate actor ID {index}")
        actors[index] = actor["category"]
    return actors


def _palette(actors, category):
    if category not in actors.values():
        raise ValueError(f"unknown target category {category}")
    palette = bytearray(256 * 3)
    for index, label in actors.items():
        # Coprime periods give each uint8 ID a stable, distinct shade.
        tone, tint = (7 * index) % 20, (7 * index) % 17
        if label == category:
            rgb = (35 + tint, 116 + 3 * tone // 2, 112 + 4 * tone // 3)
        else:
            rgb = (56 + tint, 70 + tone, 84 + 9 * tone // 10)
        palette[3 * index : 3 * index + 3] = bytes(rgb)
    return bytes(palette)


def _frames(key, mode, run):
    if run["id"] != key or run["mode"] != mode:
        raise ValueError(f"mismatched run key for {key} {mode}")
    steps = run["steps"]
    if not steps or any(s["frame"] != str(i) for i, s in enumerate(steps)):
        raise ValueError(f"invalid frame sequence for {key} {mode}")
    if any("confirmation" in s for s in steps[:-1]):
        raise ValueError(f"nonterminal confirmation for {key} {mode}")
    confirmation = steps[-1].get("confirmation")
    if "action" in steps[-1]:
        shutter = steps[-1]["action"]["kind"] == "shutter"
        if shutter != (confirmation is not None):
            raise ValueError(f"shutter and confirmation disagree for {key} {mode}")
    if confirmation is None:
        return steps
    if confirmation["frame"] != "confirm":
        raise ValueError(f"invalid confirmation key for {key} {mode}")
    return [*steps, confirmation]


def _stencil(archive, remaining, name, frame):
    if name not in remaining:
        raise ValueError(f"missing or reused stencil {name}")
    remaining.remove(name)
    if archive.getinfo(name).file_size != WIDTH * HEIGHT:
        raise ValueError(f"invalid stencil shape for {name}")
    pixels = archive.read(name)
    if sha256(pixels).hexdigest() != frame["mask_sha256"]:
        raise ValueError(f"stencil SHA-256 mismatch for {name}")
    return Image.frombytes("P", (WIDTH, HEIGHT), pixels)


def build_masks(source: Path, pairs: dict[str, dict[str, dict]]) -> dict[str, bytes]:
    """Validate the full archive and return step-left, ray-right contact sheets.

    Each column ends at its own optional confirmation. Index zero represents
    both the unlabelled background and any unused rows in the shorter column.
    """
    actors = _read_actors(source)
    images = {}
    with ZipFile(source / "stencils.zip") as archive:
        remaining = set(archive.namelist())
        if len(remaining) != len(archive.infolist()):
            raise ValueError("duplicate stencil in archive")
        for key, pair in pairs.items():
            if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
                raise ValueError(f"unsafe case ID {key!r}")
            if set(pair) != set(MODES):
                raise ValueError(f"incomplete or unexpected modes for {key}")
            for field in ("category", "anchor", "regime"):
                if pair["step"].get(field) != pair["ray"].get(field):
                    raise ValueError(f"mismatched {field} for {key}")
            columns = [_frames(key, mode, pair[mode]) for mode in MODES]
            sheet = Image.new("P", (2 * WIDTH, HEIGHT * max(map(len, columns))))
            sheet.putpalette(_palette(actors, pair["step"]["category"]))
            for x, (mode, frames) in enumerate(zip(MODES, columns)):
                for y, frame in enumerate(frames):
                    name = f"{key}_{mode}_{frame['frame']}.bin"
                    tile = _stencil(archive, remaining, name, frame)
                    sheet.paste(tile, (x * WIDTH, y * HEIGHT))
            for index, count in enumerate(sheet.histogram()):
                if index and count and index not in actors:
                    raise ValueError(f"unknown actor ID {index} in {key}")
            buffer = BytesIO()
            sheet.save(buffer, "PNG", bits=8, transparency=0, compress_level=9)
            images[key] = buffer.getvalue()
        if remaining:
            raise ValueError(f"unreferenced stencil {min(remaining)}")
    return images
