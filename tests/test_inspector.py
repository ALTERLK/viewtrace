"""Both delivery formats must preserve the recorded model inputs."""

import json
from hashlib import sha256

import pytest

from tools.inspector import assemble, read_rows


def example(root):
    frames = root / "frames" / "trial"
    rows = []
    for mode in ("step", "ray"):
        folder = frames / mode
        folder.mkdir(parents=True)
        image = b"test frame"
        (folder / "1.jpg").write_bytes(image)
        rows.append(
            {
                "id": "trial",
                "mode": mode,
                "category": "Car",
                "outcome": "pass" if mode == "ray" else "budget",
                "steps": [{"frame": "1", "jpeg_sha256": sha256(image).hexdigest()}],
            }
        )
    (root / "runs.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf8")
    return frames


def payload(path):
    tag = '<script id="evidence" type="application/json">'
    text = path.read_text(encoding="utf8")
    return json.loads(text.split(tag, 1)[1].split("</script>", 1)[0])


def test_two_formats_and_archive_round_trip(tmp_path):
    frames = example(tmp_path)
    offline = tmp_path / "docs/inspect.html"
    web = tmp_path / "docs/index.html"
    notes = tmp_path / "notes.json"
    notes.write_text(json.dumps({"trial": "literal </script> text"}), encoding="utf8")
    assemble(tmp_path, offline, None, notes, web=web)
    snapshot = offline.read_bytes()
    values = payload(offline)
    assert values["summary"] == {"pairs": 1, "step": 0, "ray": 1}
    assert values["cases"][0]["note"] == "literal </script> text"
    images = values.pop("images")
    assert len(images) == 1
    assert payload(web) == values
    assert (web.parent / "frames" / (next(iter(images)) + ".jpg")).read_bytes() == b"test frame"
    (frames / "ray/1.jpg").write_bytes(b"changed")
    with pytest.raises(ValueError, match="input JPEG changed"):
        assemble(tmp_path, offline, None, notes)
    assert offline.read_bytes() == snapshot
    assemble(tmp_path, offline, None, notes, archive=offline, web=web)
    assert offline.read_bytes() == snapshot


def test_web_must_not_replace_the_standalone_file(tmp_path):
    output = tmp_path / "inspect.html"
    with pytest.raises(ValueError, match="outputs must differ"):
        assemble(tmp_path, output, ["trial"], web=output)


def test_full_archive_rejects_incomplete_pairs(tmp_path):
    example(tmp_path)
    log = tmp_path / "runs.jsonl"
    log.write_text(log.read_text(encoding="utf8").splitlines()[0], encoding="utf8")
    with pytest.raises(ValueError, match="both camera runs"):
        read_rows(tmp_path, require_complete=True)


def test_only_camera_examples_require_images(tmp_path, monkeypatch):
    from tools import masks

    example(tmp_path)
    log = tmp_path / "runs.jsonl"
    more = log.read_text(encoding="utf8").replace('"trial"', '"extra"')
    log.write_text(log.read_text(encoding="utf8") + "\n" + more, encoding="utf8")
    monkeypatch.setattr(
        masks, "build_masks", lambda path, pairs: {k: b"test sheet" for k in pairs}
    )
    offline = tmp_path / "docs/inspect.html"
    web = tmp_path / "docs/index.html"
    assemble(tmp_path, offline, ["trial"], web=web, all_pairs=True)
    data = payload(offline)
    assert [(v["key"], v["original"]) for v in data["cases"]] == [
        ("trial", True),
        ("extra", False),
    ]
    assert set(data.pop("sheets")) == {"trial", "extra"}
    assert len(data.pop("images")) == 1
    assert (web.parent / "masks/extra.png").read_bytes() == b"test sheet"
    assert data["masks"] and data == payload(web)
