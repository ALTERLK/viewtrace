# Reproduce the experiment

## Check the evidence offline

Use Python 3.10. The runs were collected on Windows with MSVC x64. The camera rules are also portable to a Linux C++17 compiler.

```sh
python -m pip install -r requirements.txt
python verify.py
```

The verifier only needs NumPy. It opens the committed stencil archive, checks the per-frame hashes, remeasures all visible target instances and recomputes the accept/reject decisions. No UE install, model or GPU is needed. It also verifies the JPEGs embedded in the inspector against the traces and regrades both fresh masks for each revisited pose. Repeating the camera movements requires a simulator.

For the C++ and Python checks, build the native library with `./build.ps1` in PowerShell on Windows or `bash build.sh` on Linux, then run

```sh
python -m pytest -q
python -m viewtrace.fixtures
python -m viewtrace.replay results/test
python -m viewtrace.summarize results/test
python -m viewtrace.diagnose results/test
python -m viewtrace.paired_checks results/test
```

The fixture check recreates all 320 camera starts from 80 surveyed poses and the actor inventory. It reserves the four initial smoke-test actors, then uses a seeded per-class draw and four yaw offsets per reference. The trace replay re-parses recorded model outputs, rebuilds decisions and checks observed poses and terminal states. The separate NumPy verifier checks the underlying masks. The diagnostics rescore unchanged shutter decisions with narrower and wider bands and a stricter instance rule.

## Start a live session

Use a dedicated instance of [AirSimNH 1.8.1 for Windows](https://github.com/microsoft/AirSim/releases/tag/v1.8.1-windows). Extract AirSimNH.zip into a local working directory. The harness resets stencil IDs and moves the ComputerVision camera. Close the simulator when finished. The project settings are supplied per launch and do not replace the user's default settings file.

The local vision service uses [llama.cpp b13649](https://github.com/ggml-org/llama.cpp/releases/tag/b13649) for CUDA 12.4 with its matching runtime, and the [Qwen3-VL-2B-Instruct GGUF release](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/tree/52d6c8ffea26cc873ac5ad116f8631268d7eb503). Use the Q4_K_M model and Q8_0 projector. All inference runs on loopback. The full comparison used an NVIDIA GeForce RTX 3060 Laptop GPU with 6 GB of VRAM. The 1.6-second rest before each pair is outside the reported timing.

Example layout in a path without spaces, with the source repository as the current directory

```text
D:\ViewTraceLab\
    AirSimNH\WindowsNoEditor\AirSimNH\Binaries\Win64\AirSimNH.exe
    llama\llama-server.exe
    Qwen3VL-2B-Instruct-Q4_K_M.gguf
    mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf
```

In PowerShell, run the simulator and model in separate sessions. Both endpoints bind to loopback. Copy the checked-in settings to the run folder first.

```powershell
$lab = 'D:\ViewTraceLab'
Copy-Item .\settings.json "$lab\settings.json"
& "$lab\AirSimNH\WindowsNoEditor\AirSimNH\Binaries\Win64\AirSimNH.exe" "-settings=$lab\settings.json" -RenderOffscreen -Windowed -ResX=640 -ResY=360 -Unattended -NoSplash -NoSound -NoMovie -NoVSync -d3d11 "-abslog=$lab\engine.log" '-ExecCmds=t.MaxFPS 24'
```

```powershell
$lab = 'D:\ViewTraceLab'
& "$lab\llama\llama-server.exe" -m "$lab\Qwen3VL-2B-Instruct-Q4_K_M.gguf" -mm "$lab\mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf" -a qwen3vl --host 127.0.0.1 --port 18747 --offline --no-webui -ngl 99 -np 1 -c 2048 --cache-ram 0 -b 512 -ub 256 -fa on --threads 4
```

### Check native UE automation

Use a dedicated AirSimNH Development instance with no other automation jobs on its queue. This independent check needs no model. It uses the same engine log path given at launch and the loopback RPC endpoint.

~~~powershell
$lab = 'D:\ViewTraceLab'
python -m tools.engine_tests "$lab\engine.log" --out runs/engine_tests.json
~~~

This queues a transform comparison, a transient texture check and three Visual Logger tests. The script tails only the newly appended log bytes. It verifies the selected paths, completion events and queue count before returning success. If a test fails it writes the recorded verdicts and returns a nonzero exit status. The exported file excludes machine paths, worker identifiers and unrelated messages. The five tests are supplied by Unreal Engine. Camera objectives run separately through the external C++17 library.

### Run camera tests

In the repository, with the portable rules compiled, run one camera job at a time

```powershell
python -m viewtrace.audit runs/mesh_audit.json
python -m viewtrace.preflight runs/preflight.json
python -m viewtrace.run --split dev --limit 2 --out runs/smoke
python -m viewtrace.run --split test --rest 1.6 --out runs/test
python -m viewtrace.summarize runs/test
python -m viewtrace.diagnose runs/test
python -m viewtrace.paired_checks runs/test
python -m viewtrace.replay runs/test --frames
python -m viewtrace.replay runs/test --live --failed-shutters --out runs/test/engine_replay.json
python -m viewtrace.package runs/test runs/evidence
python -m viewtrace.recheck runs/test --out runs/evidence
python -m viewtrace.diagnose runs/evidence
python -m viewtrace.paired_checks runs/evidence
python tools/inspector.py runs/test runs/inspect.html
```

The live replay follows the full action sequence for each rejected photo, starting from the configured pose. The supplemental recheck jumps directly to the recorded shutter pose for every submitted photo and reads two new instance masks. Neither calls the VLM again. Use a new output directory for the recheck. It refuses to overwrite an existing archive.

### Rebuild the two camera views

Open `docs/inspect.html` for a self-contained offline viewer, or serve `docs/` from a
local web server. The hosted viewer loads camera JPEGs or a mask sheet on demand.

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory docs
```

Open `http://127.0.0.1:8000/` and select a source.

- **Original frames** shows the 44 model-input JPEGs saved for seven paired cases.
- **Data replay** covers all 256 pairs, including those seven. **Browse pairs** lets
  you search by ID and filter by target, result or starting offset. For example,
  `#case=t123-2&decision=2&view=data` opens the second decision in the chair test.
  The teal marks are the requested class. Grey indicates other labelled objects.
  The model never saw this colour map.

Press Play or use the arrow keys to step through decisions. Each overlay can
be toggled independently. **Overlay** hides the three layers together and
restores the selection. A shorter run holds its last view. In data mode,
**Check** displays a second engine capture from each camera that fired.
The model made no additional decision. Expand the evidence to inspect the
response, camera pose, recorded action, matching instances and confirmation.

To refresh both pages, read the camera bytes from the saved viewer and
the decisions and masks from `results/test`. The builder checks the hashes
of all 44 JPEGs and all 1,950 stencils before writing either page.

```sh
python tools/inspector.py results/test docs/inspect.html --archive docs/inspect.html --notes docs/examples.json --web docs/index.html --all-pairs
python verify.py
python -m pytest -q tests/test_inspector.py tests/test_masks.py
```

Each file in `docs/masks` is an indexed PNG. Its left column contains fixed turns
and its right column projected turns. Each 768 × 448 tile preserves the actor IDs
from one recorded stencil. Each column stores its decisions followed by the
confirmation, if any. Shorter columns have transparent padding. There are
1,491 decisions and 459 confirmations. The seven captions in `docs/examples.json`
describe those specific runs. Without `--all-pairs` the builder exports only the
selected camera examples and does not require a stencil archive.

The run directory includes the exact input JPEG, instance PNGs, timestamps, camera commands, raw VLM response, parsed box and verification reason. A frame pair comes from one AirSim image request. Motion after a cut is guarded by a fresh timestamp and pose check. The first render after a move is discarded.

Rerun an interrupted job using the same arguments to retain already completed trials. The packager refuses interrupted batches. Keep failed attempts separate from the clean run used for reporting. Use a new directory after changing the model, code or runtime settings. Live runs can vary with rendering, scene dynamics and hardware. The saved evidence is the reproducible scoring input.

## Source files and inputs

| Input | SHA-256 |
|---|---|
| AirSimNH.zip | `60ab2967e3562de71d4769a970a6cad256be7674345ec8500d351ac09847ba34` |
| Model | `089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae` |
| Vision projector | `f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82` |
| llama-b13649-bin-win-cuda-12.4-x64.zip | `50b4244995f05c3a1d98750f0a5f78230a2de045b295508a45c60aba71be17ab` |
| cudart-llama-bin-win-cuda-12.4-x64.zip | `8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6` |

[AirSim image API](https://microsoft.github.io/AirSim/image_apis/) · [The engine's mesh lookup](https://github.com/microsoft/AirSim/blob/v1.8.1-windows/Unreal/Plugins/AirSim/Source/AirBlueprintLib.cpp#L378-L419) · [Third-party notice](THIRD_PARTY.md)
