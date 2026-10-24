"""Run five built-in UE 4.27 smoke tests over AirSim's local console bridge.

Use a dedicated development build with its own -abslog file. Only newly
appended automation lines from the selected run can satisfy the checks.
"""

import argparse
import json
from pathlib import Path
import re
import time

from viewtrace.engine import Engine, EngineError

FILTER = (
    "GeometryProcessing.Unit.FTransform3+System.Engine.Texture2D.CreateTransient"
    "+System.Engine.VisualLogger"
)
EXPECTED = {
    "GeometryProcessing.Unit.FTransform3<float>.FTransform_Comparisons",
    "System.Engine.Texture2D.CreateTransient",
    "System.Engine.VisualLogger.Logging events",
    "System.Engine.VisualLogger.Logging segment shape",
    "System.Engine.VisualLogger.Logging simple text",
}
START = re.compile(
    r"LogAutomationCommandLine: Display: Found (\d+) automation tests based on '([^']+)'"
)
RESULT = re.compile(
    r"LogAutomationController: Display: Test Completed\. Result=\{([^}]+)\} Name=\{[^}]+\} Path=\{([^}]+)\}"
)
END = re.compile(
    r"LogAutomationCommandLine: Display: \.\.\.Automation Test Queue Empty (\d+) tests performed\."
)


def parse_batch(text):
    """Return None while pending. Reject partial, ambiguous or unrelated batches."""
    starts = list(START.finditer(text))
    if not starts:
        return None
    if len(starts) != 1 or starts[0].group(2) != FILTER:
        raise EngineError("another automation command used this log")
    first = starts[0]
    if int(first.group(1)) != len(EXPECTED):
        raise EngineError("unexpected number of selected tests")
    end = END.search(text, first.end())
    if not end:
        return None
    found = list(RESULT.finditer(text, first.end(), end.start()))
    paths = [m.group(2) for m in found]
    if set(paths) != EXPECTED or len(paths) != len(EXPECTED) or int(end.group(1)) != len(paths):
        raise EngineError("incomplete or duplicate automation results")
    # Keep the engine's exact result strings, dropping machine and worker details.
    return {
        "tests": [{"path": m.group(2), "result": m.group(1)} for m in found],
        "events": [m.group(0) for m in (first, *found, end)],
    }


def run(ue, engine_log, timeout=60):
    with engine_log.open("rb") as stream:
        stream.seek(0, 2)
        if not ue.call("simRunConsoleCommand", "Automation RunTests " + FILTER):
            raise EngineError("engine refused the automation command")
        deadline = time.monotonic() + timeout
        log = bytearray()
        while time.monotonic() < deadline:
            log.extend(stream.read())
            report = parse_batch(log.decode("utf-8", errors="replace"))
            if report is not None:
                return report
            time.sleep(0.25)
    raise TimeoutError("automation queue did not finish in the dedicated engine log")


def succeeded(report):
    return (
        all(t["result"] == "Passed" for t in report["tests"])
        and {t["path"] for t in report["tests"]} == EXPECTED
        and len(report["tests"]) == len(EXPECTED)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine_log", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with Engine() as ue:
        result = run(ue, args.engine_log)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    for item in result["tests"]:
        print(item["result"], item["path"])
    if not succeeded(result):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
