# ViewTrace

ViewTrace compares two ways to aim a camera with a vision-language model in an Unreal Engine town. Fixed 10° turns completed 204 of 256 photo tasks. Turning by the angle to the centre of the predicted box completed 232. Both runs of a pair start from the same pose with the same model. Only the turning rule changes.

For each task the model gets a screenshot and an object description and returns a box or an empty list. It has four moves. Scanning, aiming and pressing the shutter each cost one, so a camera can find the object and still run out of time. The checker scores each photo from engine data, independently of the model.

[![Side-by-side photo test from the recorded car search. The fixed controller runs out of decisions. The projected turn succeeds.](docs/preview.png)](https://alterlk.github.io/viewtrace/)

The [browser replay](https://alterlk.github.io/viewtrace/) has two views. **Original frames** shows the camera JPEGs the model saw in seven pairs, including one the fixed controller won. **Data replay** covers all 256 pairs. It colours the recorded object masks, so you can compare the model’s box with the engine’s measurements. [The garden chairs](https://alterlk.github.io/viewtrace/#case=t123-2&decision=2&view=data) are a good place to start: both cameras have used two moves, one has already taken its photo and the other is still turning. For offline use, [docs/inspect.html](docs/inspect.html) has everything in one file ([download](https://github.com/ALTERLK/viewtrace/raw/refs/heads/main/docs/inspect.html)).

In the [parked car example](https://alterlk.github.io/viewtrace/#case=t066-0&decision=1), both runs predict the same box. A 26.6° yaw correction lets one camera take the shot on its second move. On the last move, the fixed controller still has a chance to shoot. The engine measures a horizontal offset of 4.97°. The predicted box puts it at 5.95°, outside the 5.5° limit, and the controller [stops without taking a photo](docs/t066-0.md).

The Python harness runs Qwen3-VL-2B-Instruct with C++17 camera controls in Microsoft AirSimNH on UE 4.27.2. The [local web view](RUNBOOK.md#rebuild-the-two-camera-views) loads the JPEGs for each decision on demand.

## The paired test

Both methods use the same model, search sweep, shutter criteria and four-decision limit. Each starts at the same requested pose. A run includes capture, inference, control, logging and confirmation.

| Camera control | Completed | Model calls | Median | p95 | Rejected / submitted |
|---|---:|---:|---:|---:|---:|
| Fixed 10° turns | 204/256 (79.7%) | 823 | 2.23 s | 3.71 s | 17/221 |
| Projected turns | **232/256 (90.6%)** | 668 | 1.58 s | 3.40 s | 6/238 |

The difference was **+10.9 percentage points**. The projected controller won 30 pairs and the fixed controller won 2. A 10,000-draw bootstrap resampling 64 target locations gave a 95% interval of +6.6 to +15.6 points. Neighbouring locations share scenery. Timings include stalls on one laptop, with a maximum of 110.7 s.

Test and development used different anchor objects in **one map**. Live rendering can change between runs. In the 124 pairs whose first prediction was identical (111 found nothing, 13 gave the same box), the fixed turns completed 92 tasks and the projected turns 106. This is a descriptive subset. [docs/analysis.md](docs/analysis.md) covers the limits, alternative grading rules and failure counts. The results per pair are in [paired.csv](results/test/paired.csv), and [evaluation.pdf](docs/evaluation.pdf) sums them up on one page.

## What failed and how to reproduce it

* **Engine integration.** AirSim accepted `Car_35` when setting a stencil ID but returned `-1` when reading it back. The [getter](https://github.com/microsoft/AirSim/blob/v1.8.1-windows/Unreal/Plugins/AirSim/Source/AirBlueprintLib.cpp#L378-L419) lowercases the engine name only. Normalising the read key in the [adapter](viewtrace/audit.py) raised successful round trips from **8/178 to 178/178** actors with two IDs each. [Raw probes](results/mesh_audit.json)
* **Rejected submissions.** The [replay runner](viewtrace/replay.py) sent the saved camera actions to UE again. It reproduced the same rejection reason for **23/23** photos. A separate [pose check](viewtrace/recheck.py) repeated every shutter position, including successful controls, and recovered the original verdict on **459/459**. Neither check calls the model again.
* **False success.** A shot must show the same matching object on two fresh frames. Its visible mask must cover at least 360 pixels with a centroid within ±5.5° horizontally and ±8° vertically. In `t160-3` a centred sign missed by one pixel. The harness recorded `too_small`.

## Unreal Automation Framework

The [Python runner](tools/engine_tests.py) selects five built-in tests for transforms, transient textures and Visual Logger through the UE console. It reads only newly appended events, checks each expected test path and waits for the queue to finish. All five passed in the packaged development build ([results](results/engine_tests.json)). [Regression tests](tests/test_engine_tests.py) cover stale and incomplete logs.

## Check the evidence locally

From a clone with Python 3.10, run

```sh
python -m pip install numpy==1.26.0
python verify.py
```

The independent verifier remeasures 1,950 original masks and 918 revisit masks and checks all 44 example JPEGs against the logs. The [build and run guide](RUNBOOK.md) also covers the C++ tests, paired fixture generation, offline decision replay and live setup.

The experiment covers camera objectives in a packaged simulator. Its C++ code runs outside UE through a Python bridge. It does not measure navigation, game UI interaction or generalisation to other maps.

The test rules are in [PROTOCOL.md](PROTOCOL.md), the controller in [viewtrace/agent.py](viewtrace/agent.py) and the camera geometry in [native/quest.hpp](native/quest.hpp).

## Licence

[MIT](LICENSE) for the code. The camera images show Microsoft's AirSimNH map and the colour table comes from AirSim, see [THIRD_PARTY.md](THIRD_PARTY.md).
