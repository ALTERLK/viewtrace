"""Recompute every decision's geometric evidence from stencils with NumPy.

This path deliberately imports none of the agent, C++ rules or simulator code.
Only NumPy is required. It reads the ZIP in place and never extracts members.
"""

from collections import Counter, defaultdict
import base64
import hashlib
import json
import math
from pathlib import Path
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parent
SCORES = ROOT / "results" / "test"


def check(condition, why):
    if not condition:
        raise ValueError(why)


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def geometry(data, targets):
    img = np.frombuffer(data, dtype=np.uint8).reshape(448, 768)
    bins = np.bincount(img.ravel(), minlength=256)
    out = []
    focal = 384 / math.tan(math.radians(41))
    for tid in sorted(targets):
        if not bins[tid]:
            continue
        y, x = np.where(img == tid)
        dx = math.degrees(math.atan2(x.mean() - 383.5, focal))
        dy = math.degrees(math.atan2(223.5 - y.mean(), focal))
        if len(x) < 360:
            result = "too_small"
        elif abs(dx) > 5.5 or abs(dy) > 8:
            result = "off_centre"
        else:
            result = "pass"
        out.append(
            {
                "actor_id": tid,
                "verdict": result,
                "pixels": len(x),
                "bounds": [int(x.min()), int(y.min()), int(x.max()), int(y.max())],
                "yaw_error": round(dx, 4),
                "pitch_error": round(dy, 4),
            }
        )
    return sorted(out, key=lambda r: (r["verdict"] != "pass", -r["pixels"]))


def check_frame(z, seen, trial, frame, targets):
    name = f"{trial['id']}_{trial['mode']}_{frame['frame']}.bin"
    check(name not in seen, "duplicate frame")
    seen.add(name)
    check(z.getinfo(name).file_size == 448 * 768, "invalid shape")
    pixels = z.read(name)
    check(hashlib.sha256(pixels).hexdigest() == frame["mask_sha256"], "label bytes differ")
    obs = geometry(pixels, targets)
    check(obs == frame["observed"], f"measurement differs in {name}")
    return obs


def adjudicate(first, second):
    def ids(obs):
        return {x["actor_id"] for x in obs if x["verdict"] == "pass"}

    if not first:
        return "not_visible"
    if ids(first).intersection(ids(second)):
        return "pass"
    if ids(first):
        return "not_stable"
    return first[0]["verdict"]


def evaluate(run, z, seen, targets):
    steps = run["steps"]
    check(1 <= len(steps) <= 4, "invalid decision budget")
    require_after = -1
    for k, s in enumerate(steps):
        check(s["frame"] == str(k) and s["stamp"] > require_after, "invalid frame sequence")
        require_after = s["stamp"]
        first = check_frame(z, seen, run, s, targets)
        kind = s["action"]["kind"]
        if k < len(steps) - 1:
            check(kind in {"aim", "search"}, "nonterminal action expected")
    if kind == "shutter":
        conf = s["confirmation"]
        check(
            conf["stamp"] > s["stamp"] and conf["label_stamp"] > s["label_stamp"],
            "stale confirmation",
        )
        check(
            abs(conf["pitch"] - s["pitch"]) < 0.12
            and abs((conf["yaw"] - s["yaw"] + 180) % 360 - 180) < 0.12,
            "camera moved on confirmation",
        )
        second = check_frame(z, seen, run, conf, targets)
        return adjudicate(first, second)
    check(kind in {"budget", "give_up", "parse_error"}, "missing terminal decision")
    return kind


def check_revisits(records, archive, rows, cases, byclass):
    original = {
        (r["id"], r["mode"]): r for r in rows if r["steps"][-1]["action"]["kind"] == "shutter"
    }
    seen = set()
    tally = Counter()
    for rec in records:
        key = rec["id"], rec["mode"]
        check(key in original, "unexpected or duplicate revisit")
        source = original.pop(key)
        check(rec["original"] == source["outcome"], "wrong reference outcome")
        case = cases[key[0]]
        target = source["steps"][-1]
        prev = target
        observations = []
        for i, frame in enumerate(rec["frames"]):
            expected = f"{key[0]}_{key[1]}_{i}.bin"
            check(frame["frame"] == expected and expected not in seen, "invalid revisit frame")
            check(
                frame["stamp"] > prev["stamp"] and frame["label_stamp"] > prev["label_stamp"],
                "stale frame on revisit",
            )
            check(
                abs((frame["yaw"] - prev["yaw"] + 180) % 360 - 180) < 0.12
                and abs(frame["pitch"] - prev["pitch"]) < 0.12
                and math.dist(frame["pos"], prev.get("pos", case["pos"])) < 0.03,
                "wrong revisit pose",
            )
            check(archive.getinfo(expected).file_size == 448 * 768, "revisit mask shape")
            raw = archive.read(expected)
            check(hashlib.sha256(raw).hexdigest() == frame["mask_sha256"], "revisit hash changed")
            obs = geometry(raw, byclass[case["category"]])
            check(obs == frame["observed"], "revisit measurements changed")
            observations.append(obs)
            prev = frame
            seen.add(expected)
        check(len(observations) == 2, "missing confirmation on revisit")
        check(adjudicate(*observations) == rec["revisited"], "revisit outcome changed")
        tally[rec["original"], rec["revisited"]] += 1
    check(not original, "missing submitted shot")
    check(len(archive.infolist()) == len(seen), "unreferenced revisit masks")
    return tally


def check_viewer(rows):
    html = (ROOT / "docs/inspect.html").read_text(encoding="utf-8")
    contents = html.split('<script id="evidence" type="application/json">', 1)[1].split(
        "</script>", 1
    )[0]
    values = json.loads(contents)
    notes = read(ROOT / "docs/examples.json")
    photos = [v["key"] for v in values["cases"] if v["original"]]
    check(photos == list(notes), "camera example list differs")
    keys = {r["id"] for r in rows}
    check(values["masks"] is True, "missing data replay")
    check(len(values["cases"]) == len(keys), "wrong number of replay pairs")
    check({v["key"] for v in values["cases"]} == keys, "data replay list differs")
    check(set(values["sheets"]) == keys, "wrong mask sheet set")
    by_key = {(r["id"], r["mode"]): r for r in rows}
    hashes = set()
    for view in values["cases"]:
        k = view["key"]
        check(view["note"] == notes.get(k, ""), "wrong example note")
        png = base64.b64decode(values["sheets"][k], validate=True)
        check((ROOT / "docs/masks" / (k + ".png")).read_bytes() == png, "web mask changed")
        for mode in ("step", "ray"):
            row = by_key[k, mode]
            check(row == view["pair"][mode], "viewer and trace disagree")
            if view["original"]:
                hashes.update(s["jpeg_sha256"] for s in row["steps"])
    check(hashes == set(values["images"]), "viewer image set mismatch")
    rollup = {"pairs": len(rows) // 2}
    for mode in ("step", "ray"):
        rollup[mode] = sum(r["mode"] == mode and r["outcome"] == "pass" for r in rows)
    check(values["summary"] == rollup, "wrong inspector totals")
    page = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    tag = '<script id="evidence" type="application/json">'
    web = json.loads(page.split(tag, 1)[1].split("</script>", 1)[0])
    expected = {"cases": values["cases"], "summary": rollup, "masks": True}
    check(web == expected, "web replay differs")
    for h in hashes:
        b = base64.b64decode(values["images"][h], validate=True)
        check(hashlib.sha256(b).hexdigest() == h, "viewer JPEG changed")
        check((ROOT / "docs/frames" / (h + ".jpg")).read_bytes() == b, "web JPEG changed")
    print("inspector", len(keys), "pairs,", len(photos), "with", len(hashes), "camera JPEGs")


def main():
    manifest = read(SCORES / "manifest.json")
    path = ROOT / "cases" / "quests.json"
    check(
        hashlib.sha256(path.read_bytes()).hexdigest() == manifest["cases_sha256"],
        "case file mismatch",
    )
    all_cases = read(path)
    cases = {r["id"]: r for r in all_cases if r["split"] == "test"}
    test = {r["anchor"] for r in cases.values()}
    dev = {r["anchor"] for r in all_cases if r["split"] == "dev"}
    check(
        len(cases) == 256 and test.isdisjoint(dev) and len(test) == 64 and len(dev) == 16,
        "split mismatch",
    )
    expected = {(cid, mode) for cid in cases for mode in ("step", "ray")}
    actors = read(SCORES / "actors.json")
    byclass = defaultdict(set)
    for v in actors.values():
        byclass[v["category"]].add(v["id"])
    rows = [
        json.loads(s) for s in (SCORES / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    check_viewer(rows)
    decisions = {}
    seen = set()
    rejected = {}
    with zipfile.ZipFile(SCORES / "stencils.zip") as z:
        for r in rows:
            key = (r["id"], r["mode"])
            check(key in expected and key not in decisions, "duplicate or unknown trial")
            case = cases[key[0]]
            check(
                all(case[k] == r[k] for k in ("category", "regime", "anchor")), "fixture differs"
            )
            result = evaluate(r, z, seen, byclass[r["category"]])
            check(result == r["outcome"], f"trial {key} changed")
            decisions[key] = result
            if r["steps"][-1]["action"]["kind"] == "shutter" and result != "pass":
                rejected[key] = result
        check(len(seen) == len(z.infolist()), "unreferenced or duplicate stencil")
    check(set(decisions) == expected, "missing pair")
    print(len(seen), "instance frames,", len(rows), "trials,", len(test), "test anchors")
    report = read(SCORES / "summary.json")
    for m in ("step", "ray"):
        counts = Counter(x for (_, mode), x in decisions.items() if mode == m)
        check(
            dict(counts) == report[m]["outcomes"] and counts["pass"] == report[m]["passed"],
            "totals mismatch",
        )
        times = [r["elapsed_ms"] for r in rows if r["mode"] == m]
        check(report[m]["median_ms"] == round(float(np.median(times)), 1), "median differs")
        check(report[m]["p95_ms"] == round(float(np.percentile(times, 95)), 1), "p95 differs")
        print(m, counts["pass"], "/", len(cases), "median", report[m]["median_ms"], "ms")
    diffs = Counter(
        (decisions[c, "step"] == "pass", decisions[c, "ray"] == "pass") for c in cases
    )
    for k, v in {
        "both": (True, True),
        "step_only": (True, False),
        "ray_only": (False, True),
        "neither": (False, False),
    }.items():
        check(report["comparison"][k] == diffs[v], "discordant-pair mismatch")
    replay = read(SCORES / "engine_replay.json")
    check(
        len(replay) == len(rejected)
        and {(r["id"], r["mode"]): r["outcome"] for r in replay} == rejected,
        "rejected shutter set incomplete",
    )
    print(
        "recorded live replays",
        sum(r["outcome"] == r["replay"] for r in replay),
        "/",
        len(replay),
    )
    check(all(r["match"] == (r["outcome"] == r["replay"]) for r in replay), "live replay flag")
    repeats = [
        json.loads(s) for s in (SCORES / "recheck.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    with zipfile.ZipFile(SCORES / "recheck.zip") as archive:
        tally = check_revisits(repeats, archive, rows, cases, byclass)
    print(
        "shutter pose revisits",
        sum(n for (a, b), n in tally.items() if a == b),
        "/",
        len(repeats),
    )
    api = read(ROOT / "results" / "mesh_audit.json")
    check(len(api) == len({r["actor"] for r in api}) == 178, "mesh inventory")
    for r in api:
        check([v[0] for v in r["tests"]] == [37, 91], "expected two probes")
        check(
            r["raw_ok"] == all(ok and v == a for v, ok, a, _ in r["tests"]), "original API result"
        )
        check(r["fixed_ok"] == all(ok and v == b for v, ok, _, b in r["tests"]), "adapter result")
    print(
        "original reads",
        sum(r["raw_ok"] for r in api),
        "normalised",
        sum(r["fixed_ok"] for r in api),
    )
    preflight = read(ROOT / "results" / "preflight.json")
    check(
        len(preflight) == 80 and {p["anchor"] for p in preflight} == dev | test,
        "reference set changed",
    )
    for p in preflight:
        check(
            p["valid"]
            and len(p["frames"]) == 2
            and all(
                f["actor_id"] == actors[p["anchor"]]["id"] and f["verdict"] == "pass"
                for f in p["frames"]
            ),
            "reference checks differ",
        )
    print("All recorded scores agree with the independent scorer.")


if __name__ == "__main__":
    main()
