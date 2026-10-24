import json
from pathlib import Path

import pytest

from tools.engine_tests import EXPECTED, FILTER, parse_batch, run, succeeded
from viewtrace.engine import EngineError

PROOF = Path(__file__).resolve().parents[1] / "results/engine_tests.json"


def evidence():
    return json.loads(PROOF.read_text(encoding="utf8"))


def test_stored_ue_automation_results():
    recorded = evidence()
    assert parse_batch("\n".join(recorded["events"])) == recorded
    assert succeeded(recorded)


def test_wait_for_current_queue_and_ignore_old_results(tmp_path):
    log = tmp_path / "engine.log"
    prior = "\n".join(evidence()["events"]) + "\n"
    log.write_text(prior)

    class FakeConsole:
        def call(self, command, arg):
            assert command == "simRunConsoleCommand"
            assert arg == "Automation RunTests " + FILTER
            # An earlier passing batch cannot override the new failure.
            with log.open("a") as f:
                f.write(prior.replace("{Passed}", "{Failed}", 1))
            return True

    assert not succeeded(run(FakeConsole(), log))


def test_partial_queue_cannot_pass():
    lines = evidence()["events"]
    assert parse_batch("\n".join(lines[:-1])) is None
    assert parse_batch("\n".join(lines[1:])) is None
    with pytest.raises(EngineError, match="incomplete"):
        parse_batch("\n".join(lines[:1] + lines[2:]))


def test_duplicate_and_unexpected_results_are_rejected():
    lines = evidence()["events"]
    with pytest.raises(EngineError, match="duplicate"):
        parse_batch("\n".join(lines[:2] + lines[1:]))
    with pytest.raises(EngineError, match="another"):
        parse_batch("\n".join(lines).replace(FILTER, "Other.Filter"))
    assert not succeeded({"tests": []})
    assert len(EXPECTED) == 5
