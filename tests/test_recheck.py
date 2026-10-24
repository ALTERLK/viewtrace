import io
import zipfile

import numpy as np
import pytest

from viewtrace.engine import EngineError, Frame
from viewtrace.native import Rules
from viewtrace.paired_checks import completion_curve, describe, same_detection
from viewtrace.recheck import revisit, select_shots
from viewtrace.scene import PALETTE
from verify import check_revisits


def synthetic_frame(t, ident=31):
    img = np.zeros((448, 768, 3), np.uint8)
    img[200:250, 355:395, :] = PALETTE[ident]
    return Frame(img, img, [0, 0, 0], 0, 0, t, t + 1)


class Camera:
    def __init__(self, confirm):
        self.frames = iter([synthetic_frame(7), synthetic_frame(8), confirm])

    def move(self, xyz, yaw, pitch):
        assert xyz == [0, 0, 0] and yaw == pitch == 0

    def capture(self):
        return next(self.frames)


CASE = dict(id="sample", pos=[0, 0, 0], category="Car")
SHOT = dict(yaw=0.0, pitch=0.0, stamp=4, label_stamp=5, action=dict(kind="shutter"))
ROW = dict(id="sample", mode="step", steps=[SHOT], outcome="pass")
ITEMS = {"Car_1": dict(id=31, category="Car"), "Car_2": dict(id=42, category="Car")}


@pytest.mark.parametrize("ident,expected", [(31, "pass"), (42, "not_stable")])
def test_revisit_with_positive_and_swapped_controls(ident, expected):
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, "w") as z:
        row = revisit(Camera(synthetic_frame(10, ident)), Rules(), ITEMS, CASE, ROW, z)
        assert row["revisited"] == expected
    with zipfile.ZipFile(mem) as z:
        check_revisits([row], z, [ROW], {"sample": CASE}, {"Car": {31, 42}})
        with pytest.raises(ValueError, match="missing"):
            check_revisits([], z, [ROW], {"sample": CASE}, {"Car": {31, 42}})
        row["frames"][1]["stamp"] = row["frames"][0]["stamp"]
        with pytest.raises(ValueError, match="stale"):
            check_revisits([row], z, [ROW], {"sample": CASE}, {"Car": {31, 42}})


def test_stale_live_revisit_fails_closed():
    with zipfile.ZipFile(io.BytesIO(), "w") as z, pytest.raises(EngineError, match="stale"):
        revisit(Camera(synthetic_frame(8)), Rules(), ITEMS, CASE, ROW, z)


def test_revisit_includes_all_shutters_only():
    other = dict(ROW, outcome="not_visible")
    budget = dict(ROW, outcome="budget", steps=[{"action": {"kind": "budget"}}])
    assert select_shots([ROW, budget, other]) == [ROW, other]


def test_cumulative_pass_curve_excludes_non_passes():
    rows = [dict(ROW, steps=[SHOT] * n) for n in (1, 2, 4, 4)] + [dict(ROW, outcome="too_small")]
    assert completion_curve(rows) == [1, 2, 2, 4]


def test_paired_first_frames_compare_empty_valid_and_invalid():
    empty = dict(box=None, action=dict(kind="search"))
    bad = dict(box=None, action=dict(kind="parse_error"))
    box = dict(box=[2, 3, 4, 5], action=dict(kind="aim"))
    assert same_detection(empty, empty) == "both_empty"
    assert same_detection(empty, bad) == "parse_error"
    assert same_detection(empty, box) == "one_empty"
    assert same_detection(box, box) == "equal_box"
    assert same_detection(box, dict(box, box=[1, 2, 3, 4])) == "different_boxes"


def test_equal_response_subset_is_separate_from_primary():
    def make(mode, box, result):
        s = dict(SHOT, box=box, jpeg_sha256=mode, mask_sha256="m")
        return dict(ROW, mode=mode, steps=[s], regime="near", outcome=result)

    a = make("step", [1, 2, 3, 4], "off_centre")
    b = make("ray", [1, 2, 3, 4], "pass")
    c = make("ray", [1, 2, 3, 5], "pass")
    d = describe([(a, b), (a, c)])
    assert d["primary"]["pairs"] == 2
    assert d["first_frame"]["equal_valid_response_subset"] == {"pairs": 1, "step": 0, "ray": 1}
    assert d["first_frame"]["identical_jpegs"] == 0
    assert d["failure_when_other_passed"]["step"] == {"off_centre": 2}
