import numpy as np
import pytest

from viewtrace.agent import Controller, InvalidPrediction, parse
from viewtrace.native import Rules
from viewtrace.referee import indices, inspect, verdict
from viewtrace.scene import PALETTE, wrap


@pytest.fixture(scope="module")
def rules():
    return Rules()


@pytest.mark.parametrize(
    "text,expected",
    [
        ("[]", None),
        ("[1,2,3,4]", [1, 2, 3, 4]),
        ('{"bbox_2d":[5,6,9,20]}', [5, 6, 9, 20]),
        (
            '\x60\x60\x60json\n[{"bbox_2d":[0,2,1000,400],"label":"car"}]\n\x60\x60\x60',
            [0, 2, 1000, 400],
        ),
    ],
)
def test_single_model_box(text, expected):
    assert parse(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "null",
        "{}",
        "[1,2,3]",
        "not found",
        "[1,1,1,5]",
        "[1,5,2,4]",
        "[0,NaN,4,7]",
        "[0,0,1001,3]",
        "[-1,0,1,1]",
        "[0,true,1,9]",
        '[{"bbox_2d":[1,2,4,8]},{"bbox_2d":[0,1,3,4]}]',
        "[] extra text",
    ],
)
def test_invalid_data_fail_closed(text):
    with pytest.raises(InvalidPrediction):
        parse(text)


def test_sweep_anchored_to_original_view(rules):
    ctl = Controller(rules, "ray", 168, -2)
    assert ctl.decide(None, 168, -2, False)["yaw"] == 230
    assert ctl.decide(None, -130, 0, False) == {"kind": "search", "yaw": 106.0, "pitch": -2}
    assert ctl.decide(None, 106, 1, False)["kind"] == "give_up"
    assert wrap(-130.0 - 230.0) == 0.0


@pytest.mark.parametrize("mode", ["ray", "step"])
def test_budget_and_shutter(rules, mode):
    ctl = Controller(rules, mode, 0, 0)
    assert ctl.decide([450, 450, 550, 550], 0, 0, True) == {"kind": "shutter"}
    assert ctl.decide([760, 450, 830, 550], 0, 0, True) == {"kind": "budget"}
    assert ctl.decide(None, 0, 0, True) == {"kind": "give_up"}


def test_motion_is_not_a_verdict(rules):
    box = [800, 450, 900, 550]
    motions = [Controller(rules, m, 0, 0).decide(box, 0, 0, False) for m in ["ray", "step"]]
    assert motions[1]["yaw"] == 10
    assert motions[0]["yaw"] == pytest.approx(31.319, abs=0.04)
    assert motions[0]["pitch"] == 0
    assert all(a["kind"] == "aim" for a in motions)


def test_target_and_distractor_have_different_ids(rules):
    rgb = np.zeros((448, 768, 3), np.uint8)
    rgb[200:240, 365:405, :] = PALETTE[1]
    rgb[200:240, 75:115, :] = PALETTE[2]
    ids = indices(rgb)
    assert inspect(ids, [1], rules)[0]["verdict"] == "pass"
    assert inspect(ids, [2], rules)[0]["verdict"] == "off_centre"
    assert inspect(ids, [3], rules) == []
    assert verdict(inspect(ids, [1], rules), inspect(ids, [2], rules)) == "not_stable"


def test_minimum_pixels_and_stable_instance(rules):
    arr = np.zeros((448, 768), np.uint8)
    arr[215:233, 374:394] = 77
    m = rules.measure(arr, 77)
    assert m["pixels"] == 360 and m["verdict"] == "pass"
    assert verdict([m], [dict(m, actor_id=4)]) == "not_stable"
    assert verdict([m], [m]) == "pass"
    arr[215, 374] = 0
    assert rules.measure(arr, 77)["verdict"] == "too_small"
    assert verdict([], []) == "not_visible"


@pytest.mark.parametrize("id_", [-1, 0, 256])
def test_invalid_target(rules, id_):
    with pytest.raises(ValueError):
        rules.measure(np.zeros((448, 768), np.uint8), id_)


def test_unexpected_size(rules):
    with pytest.raises(ValueError):
        rules.measure(np.ones((720, 1280), np.uint8), 1)


def test_invalid_ray(rules):
    with pytest.raises(ValueError):
        rules.aim([0, 0, 1000, 1000], float("nan"), False)
