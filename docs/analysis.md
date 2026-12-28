# Reading the result

[Primary comparison](../README.md) · [Protocol](../PROTOCOL.md) · [Trial log](../results/test/runs.jsonl) · [Breakdowns](../results/test/summary.json)

## How much did the action budget matter?

A fixed step can require several turns before the controller can submit. Projection uses the known field of view to estimate a turn in one step. Both methods use the same box-to-angle calculation to decide when to press the shutter. These are cumulative completions out of 256, read from the saved traces. Both controllers ran with the same four-decision budget.

| Controller | By decision 1 | By decision 2 | By decision 3 | By decision 4 |
|---|---:|---:|---:|---:|
| Fixed | 6 | 37 | 124 | 204 |
| Projected | 5 | 134 | 191 | 232 |

| Start offset from the reference | Fixed | Projected |
|---|---:|---:|
| Narrow, 13–33° | 109/128 | 118/128 |
| Wide, 53–79° | 95/128 | 114/128 |

The fixed baseline was deliberately simple. A different step size or a larger budget could change the comparison. No optimal policy is claimed.

## Were the observations identical?

The camera starts match by design. The simulator runs continuously. The first JPEGs were byte-identical for 0/256 pairs and the indexed masks for 142/256. Both methods returned an empty first detection in 111 pairs and identical box coordinates in 13. Restricting the comparison to these 124 pairs leaves 92 fixed and 106 projected completions. This subset depends on model output and can favour specific tasks. It cannot isolate the causal effect of turning.

## Which tasks failed?

| Recorded symptom | Fixed | Projected |
|---|---:|---:|
| Pass | 204 | 232 |
| No action budget left | 16 | 1 |
| Rejected shutter | 17 | 6 |
| Search ended despite qualifying area | 19 | 17 |
| No qualifying area during search | 0 | 0 |
| Invalid response | 0 | 0 |

A qualifying area means a matching instance reached 360 pixels at least once. It can still be occluded or difficult to recognise. A missed submission describes what happened, without assuming the model's reason.

## Do the grading thresholds decide the result?

These secondary checks keep the original actions and rescore the photos. The last row requires the specific reference object to be present and centred on both frames. The model was only told the class.

| Rule | Fixed / 256 | Projected / 256 | Difference |
|---|---:|---:|---:|
| ±4° horizontal, ±6° vertical | 142 | 221 | +30.9 pp |
| Primary window, ±5.5° and ±8° | 204 | 232 | +10.9 pp |
| ±7° horizontal, ±10° vertical | 214 | 234 | +7.8 pp |
| Primary window, anchor only | 159 | 177 | +7.0 pp |

## Did the engine reproduce the result?

The [action replay](../results/test/engine_replay.json) starts from the original pose and repeats every action leading to a rejected submission. It agreed on the reason for 23 of 23 rejections. The supplementary [pose recheck](../results/test/recheck.jsonl) visits each final shutter pose directly and takes two new measurements. The table below compares original and revisited verdicts. Runs without a shutter have no submission to check.

| Original | Revisited | Count |
|---|---|---:|
| off_centre | off_centre | 14 |
| pass | pass | 436 |
| too_small | too_small | 9 |

All submitted poses reproduced their original verdict. The live scene can change over time. The replay checks camera execution and scoring. It cannot establish that a fresh model sample would choose the same actions.

## Which runs entered the table?

The [development split and two incomplete runs](../results/pilots.json) are separate. On 64 development starts the fixed and projected controls completed 52 and 56. A test attempt stopped after 64 pairs on an inference timeout. A lower GPU offload attempt stopped after 22 pairs when an HTTP connection closed. The inference client now opens a connection per request and allows 120 seconds. Both partial runs were discarded in full. Their test starts were seen during troubleshooting. The scoring rules, case split, prompt and controllers remained fixed. The reported test uses the full GPU profile and covers every pair from the first start.

All runs used one AirSimNH town. The 80 reference poses were screened for feasibility with the engine. Small, occluded and unreachable targets are underrepresented. Results describe this fixture and cannot establish performance in a commercial title.

[Secondary calculations](../results/test/paired_checks.json) · [Tolerance regrades](../results/test/diagnostics.json) · [Run guide](../RUNBOOK.md)
