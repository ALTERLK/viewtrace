# Frozen evaluation protocol

## Question

Can a screenshot-driven bot finish a photo objective more often by turning through the angle implied by a visual prediction, given the same observations and action budget as a fixed-step controller?

The comparison uses the packaged Windows AirSimNH town, UE 4.27.2, ComputerVision mode, a 768 × 448 camera with 82° horizontal field of view, and one local Qwen3-VL-2B-Instruct model. Camera movement is kinematic. Each trial starts at a configured position and can change only yaw and pitch. Scoring uses the rendered scene and a separate instance buffer from the simulator.

## Fixtures and split

The checked-in configuration is the sampling frame. A survey used scene geometry and stencils to find 80 feasible reference shots from seven classes. Stop sign references favour readable front faces. Framing checks precede model scoring. For some locations a different instance of the same class is also in view. A valid shot of any instance of the requested class counts.

The development targets are 16 anchor actors with four starts each. The test targets are 64 other anchor actors with four starts each. The two narrow offsets are drawn from 13° to 33° to either side, and the two wide offsets from 53° to 79°. Pitch varies by up to 10°. Initial angular offset describes the anchor, not guaranteed visibility of any particular class. These groups share a map, object models, nearby actors and potentially overlapping sightlines. They are not independent worlds.

The agent receives the noun and RGB JPEG only. The controller has its own pose. The agent has no actor IDs, world positions, segmentation labels, reference headings or score feedback. A target label is assigned to each supported actor once at setup. The controller parses one normalized bounding box or an empty list. Malformed and ambiguous responses end the trial as parse errors.

## Control and outcome

Both controllers get at most four model decisions. A missing detection triggers a yaw sweep of +62°, then −62° relative to the start. Both can submit only when the predicted direction is within 5.5° horizontally and 8° vertically. Otherwise the step controller moves 10° per out-of-band axis. The other controller projects the box centre through a pinhole camera and turns by the estimated angle. The order of the two methods alternates by case. A model warm-up is excluded. Requests use greedy decoding and disable prompt caching.

A submitted photograph passes only when the same instance of the requested class has at least 360 stencil pixels and the visible mask centroid is within the angular bands on two fresh frames. A mask cannot be the reason to turn or press the shutter. Failures separate invalid model output, exhausted search, exhausted decision budget, insufficient visibility, poor framing and unstable confirmation. Infrastructure interruptions stop a run and are logged separately. Restarting a batch skips completed rows. All 256 pairs must be present for analysis.

## Analysis

The primary endpoint is the difference in completion rates across the paired test starts. Report discordant pairs, the number of rejected submissions, and p50 and p95 wall-clock time per task, including screenshot capture, inference, logging and verification. A 10,000-draw percentile bootstrap resamples the 64 anchor groups with replacement, retaining their starts. This interval describes sampling variation in this map under that grouping assumption. It does not account for correlation across nearby anchors or repeated equivalent meshes.

The fault reproduction endpoint is agreement on **all rejected shutter submissions**, replaying the saved actions in the engine without re-sampling the model. Trials that never submitted a photograph are reported separately. The adapter regression checks two distinct stencil values on each of 178 named actors. It measures API consistency, independently of policy success.
