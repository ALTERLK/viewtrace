import io
import zipfile

import numpy as np
import pytest

from verify import adjudicate, check_frame, geometry
from viewtrace.diagnose import accepted, split_failure
from viewtrace.native import Rules
from viewtrace.referee import inspect


def test_independent_numpy_scorer_matches_cpp():
    rng = np.random.default_rng(144)
    rules = Rules()
    for _ in range(20):
        mask = np.zeros((448, 768), np.uint8)
        for i in range(1, 5):
            x, y, w, h = (
                rng.integers(0, 760),
                rng.integers(0, 445),
                rng.integers(5, 80),
                rng.integers(5, 80),
            )
            mask[y : y + h, x : x + w] = i
        ids = [1, 2, 3, 4, 5]
        assert geometry(mask.tobytes(), ids) == inspect(mask, ids, rules)


@pytest.mark.parametrize(
    "area,yaw,expected", [(360, 5.5, True), (359, 0, False), (360, -5.51, False)]
)
def test_sensitivity_regrade(area, yaw, expected):
    obs = [dict(pixels=area, yaw_error=yaw, pitch_error=-1, actor_id=7)]
    frame = {"action": {"kind": "shutter"}, "observed": obs, "confirmation": {"observed": obs}}
    assert accepted(frame, 5.5, 8) == expected


def test_confirmation_requires_same_target():
    a = [{"actor_id": 1, "verdict": "pass"}]
    b = [{"actor_id": 2, "verdict": "pass"}]
    assert adjudicate(a, b) == "not_stable"


def test_corrupted_evidence_is_rejected():
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, "w") as z:
        z.writestr("example_ray_0.bin", bytes(448 * 768))
    with zipfile.ZipFile(mem) as z, pytest.raises(ValueError, match="differ"):
        check_frame(
            z, set(), dict(id="example", mode="ray"), dict(frame="0", mask_sha256="0" * 64), [1]
        )


def test_search_diagnostics_do_not_claim_causality():
    def sample(n):
        return {
            "outcome": "give_up",
            "steps": [{"action": {"kind": "give_up"}, "observed": [{"pixels": n}]}],
        }

    assert split_failure(sample(0)) == "no qualifying area during search"
    assert split_failure(sample(360)) == "search ended despite qualifying area"
