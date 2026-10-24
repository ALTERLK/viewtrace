import json
from dataclasses import replace

import numpy as np
import pytest

from viewtrace.audit import audit, assign
from viewtrace.engine import EngineError, Frame, angles, pose
from viewtrace.run import ROOT, read_cases, same_camera
from viewtrace.scene import capture_at, wrap
from viewtrace.summarize import paired, compare


class Registry:
    def __init__(self):
        self.ids = {"car_1": 0, "bin_3": 0}

    def call(self, cmd, *args):
        if cmd == "simListSceneObjects":
            return ["Car_1", "bin_3", "UnrelatedActor"]
        assert cmd == "simGetSegmentationObjectID"
        return self.ids.get(args[0], -1)

    def label(self, name, value):
        if name not in ["Car_1", "bin_3"]:
            return False
        self.ids[name.lower()] = value
        return True


def test_asymmetric_mesh_api_and_lowercase_controls():
    engine = Registry()
    rows = audit(engine)
    assert [r["raw_ok"] for r in rows] == [False, True]
    assert all(r["fixed_ok"] for r in rows)
    assert engine.ids == {"car_1": 0, "bin_3": 0}
    with pytest.raises(EngineError):
        assign(engine, "missing")


def test_reject_ambiguous_names():
    class Ambiguous(Registry):
        def call(self, *args):
            return ["Car_1", "Car_1"]

    with pytest.raises(EngineError):
        audit(Ambiguous())


def fake_frame(t, yaw=0):
    return Frame(np.zeros((1, 1)), np.zeros((1, 1)), [0, 0, 0], yaw, 0, t, t + 1)


def test_freshness_and_pose():
    f = fake_frame(12, 179.99)
    assert same_camera(f, fake_frame(13, -180))
    assert not same_camera(f, fake_frame(12, 179.99))
    assert not same_camera(f, replace(f, stamp=13))
    assert not same_camera(f, fake_frame(13, 178))
    assert not same_camera(f, replace(fake_frame(13, 179.99), pos=[0, 0, 0.04]))


class Sequence:
    def __init__(self, fs):
        self.it = iter(fs)

    def move(self, *args):
        pass

    def capture(self):
        return next(self.it)


def test_cut_skips_first_capture_and_mismatched_pose():
    f, n = capture_at(
        Sequence([fake_frame(10), fake_frame(11, 9), fake_frame(12)]), [0, 0, 0], 0, 0
    )
    assert f.stamp == 12 and n == 3


def test_stale_frames_stop_batch():
    with pytest.raises(EngineError):
        capture_at(Sequence([fake_frame(18)] * 5), [0, 0, 0], 0, 0, previous=22)


@pytest.mark.parametrize("yaw,pitch", [(0, 0), (90, 12), (-190, -23), (370, 47), (-179, -1)])
def test_camera_attitude(yaw, pitch):
    a, b = angles(pose(0, 0, -1.6, yaw, pitch)["orientation"])
    assert abs(wrap(a - yaw)) < 1e-5 and abs(b - pitch) < 1e-5


def test_no_duplicate_or_overlapping_anchors(tmp_path):
    p = tmp_path / "cases.json"
    records = [
        {"id": "d1", "split": "dev", "anchor": "test"},
        {"id": "t1", "split": "test", "anchor": "test"},
    ]
    p.write_text(json.dumps(records))
    with pytest.raises(ValueError, match="overlap"):
        read_cases(p, "test")
    p.write_text(json.dumps([records[0], records[0]]))
    with pytest.raises(ValueError, match="duplicate"):
        read_cases(p, "dev")


def test_frozen_split():
    dev = read_cases(ROOT / "cases/quests.json", "dev")
    test = read_cases(ROOT / "cases/quests.json", "test")
    assert len(dev) == 64 and len(test) == 256
    assert len({r["anchor"] for r in test}) == 64
    assert {r["anchor"] for r in dev}.isdisjoint(r["anchor"] for r in test)


def test_paired_comparison_rejects_incomplete_and_duplicate_runs():
    case = dict(id="a", anchor="Car_1", category="Car", regime="near")
    a = dict(case, mode="step", outcome="budget", elapsed_ms=1000.0)
    b = dict(case, mode="ray", outcome="pass", elapsed_ms=900.0)
    with pytest.raises(ValueError, match="duplicate"):
        list(paired([a, a], [case]))
    with pytest.raises(ValueError, match="missing"):
        list(paired([b], [case]))
    stats = compare(list(paired([a, b], [case])))
    assert stats["ray_only"] == 1 and stats["delta_pp"] == 100
    assert stats["median_paired_time_diff_ms"] == -100


def test_only_tolerate_last_bit_rounding_for_replay():
    from viewtrace.replay import same_action

    a = {"kind": "aim", "yaw": 10.0, "pitch": 0.25}
    assert same_action(a, dict(a, yaw=10.0 + 1e-12))
    assert not same_action(a, dict(a, yaw=10.0 + 1e-6))
    assert not same_action(a, dict(a, kind="search"))
    assert not same_action(a, dict(a, pitch=float("nan")))
    assert not same_action(a, {"kind": "aim", "yaw": 10.0})
