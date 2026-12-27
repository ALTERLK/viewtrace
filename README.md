# ViewTrace

A vision-language bot has up to four decisions to find and photograph an object in an Unreal Engine town. The bot can scan, aim or press the shutter. **The model never grades its own shot.**

[**Compare camera turns online**](https://alterlk.github.io/viewtrace/) · [One-page evaluation](docs/evaluation.pdf) · [Download the offline inspector](https://github.com/ALTERLK/viewtrace/raw/refs/heads/main/docs/inspect.html) · [All 256 pairs](results/test/paired.csv) · [How to reproduce](RUNBOOK.md)

ViewTrace combines a Python test harness, C++17 camera controls and an independent scoring layer in Microsoft AirSimNH on UE 4.27.2. Qwen3-VL-2B-Instruct predicts a box or an empty list from a screenshot and an object description. Turning through the angle to the predicted centre completed **232/256** tasks, compared with **204/256** for fixed 10° turns.

[![Side-by-side photo test from the recorded car search. The fixed controller runs out of decisions. The projected turn succeeds.](docs/preview.png)](https://alterlk.github.io/viewtrace/)

In `t066-0` both runs started with the same box prediction. A 26.6° yaw correction let the bot submit on decision two. The fixed controller reached an acceptable view but ran out of decisions before it submitted. Open the downloaded HTML locally to step through seven examples, including a case the fixed controller won. The inspector needs no network connection. The [local web view](RUNBOOK.md#rebuild-the-two-camera-views) loads only the JPEGs needed for each decision.

## The paired test

Both methods use the same model, search sweep, shutter criteria and four-decision limit. Each starts at the same requested pose. A run includes capture, inference, control, logging and confirmation.

| Camera control | Completed | Model calls | Median | p95 | Rejected / submitted |
|---|---:|---:|---:|---:|---:|
| Fixed 10° turns | 204/256 (79.7%) | 823 | 2.23 s | 3.71 s | 17/221 |
| Projected turns | **232/256 (90.6%)** | 668 | 1.58 s | 3.40 s | 6/238 |

The difference was **+10.9 percentage points**. The projected controller won 30 pairs and the fixed controller won 2. A 10,000-draw bootstrap resampling 64 target locations gave a 95% interval of +6.6 to +15.6 points. Neighbouring locations share scenery. Timings include stalls on one laptop, with a maximum of 110.7 s.

Test and development used different anchor objects in **one map**. Live rendering can change between runs. In the 124 pairs with the same valid initial prediction, the two methods completed 92 and 106 tasks respectively. This is a descriptive subset. [See the limits, alternative grading rules and failure counts](docs/analysis.md).

## What failed and how to reproduce it

* **Engine integration.** AirSim accepted `Car_35` when setting a stencil ID but returned `-1` when reading it back. The [getter](https://github.com/microsoft/AirSim/blob/v1.8.1-windows/Unreal/Plugins/AirSim/Source/AirBlueprintLib.cpp#L378-L419) lowercases the engine name only. Normalising the read key in the [adapter](viewtrace/audit.py) raised successful round trips from **8/178 to 178/178** actors with two IDs each. [Raw probes](results/mesh_audit.json)
* **Rejected submissions.** The [replay runner](viewtrace/replay.py) sent the saved camera actions to UE again. It reproduced the same rejection reason for **23/23** photos. A separate [pose check](viewtrace/recheck.py) repeated every shutter position, including successful controls, and recovered the original verdict on **459/459**. Neither check calls the model again.
* **False success.** A shot must show the same matching object on two fresh frames. Its visible mask must cover at least 360 pixels with a centroid within ±5.5° horizontally and ±8° vertically. In `t160-3` a centred sign missed by one pixel. The harness recorded `too_small`.

## Unreal Automation Framework

The [Python runner](tools/engine_tests.py) selects five built-in tests for transforms, transient textures and Visual Logger through the UE console. It reads only newly appended events, checks each expected test path and waits for the queue to finish. All five passed in the packaged development build. [Engine results](results/engine_tests.json) · [Regression tests for stale and incomplete logs](tests/test_engine_tests.py)

## Check the evidence locally

From a clone with Python 3.10, run

```sh
python -m pip install numpy==1.26.0
python verify.py
```

The independent verifier remeasures 1,950 original masks and 918 revisit masks and checks all 44 example JPEGs against the logs. The [build and run guide](RUNBOOK.md) also covers the C++ tests, paired fixture generation, offline decision replay and live setup.

The experiment covers camera objectives in a packaged simulator. Its C++ code runs outside UE through a Python bridge. It does not measure navigation, game UI interaction or generalisation to other maps.

[Protocol](PROTOCOL.md) · [Controller](viewtrace/agent.py) · [Camera geometry](native/quest.hpp) · [Reproducibility checks](.github/workflows/check.yml) · [Third-party materials](THIRD_PARTY.md)
