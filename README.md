# SO101 VLA Studio

**A local workspace for teleoperation, dataset curation and observable policy deployment.**

[中文](README.zh-CN.md) · [Interactive presentation](showcase/) · [Quickstart](docs/QUICKSTART.md) · [Integration status](docs/INTEGRATION.md)

![SO101 VLA Studio](showcase/assets/studio-live.png)

*Fresh UI demonstration with synthetic data. No physical arm, camera or policy is connected.*

Observe two cameras, collect episodes, inspect and annotate demonstrations, and compare
selected policy targets, sent commands and observed joint feedback in one browser workspace.
Built on **Hugging Face LeRobot**: this project's contributions are the Studio, data tools
and engineering integrations. ACT, SmolVLA and RTC foundations come from upstream.

## Explore

- **On GitHub:** browse screenshots and the previously published robot clip below.
- **Browser-only:** download and open `showcase/index.html`. Try the timeline, joint
  buttons, annotation marker and signal comparison using synthetic browser data.
- **Local Studio:** run the Python app with a small generated demo fixture. No arm,
  GPU, model weights, npm or cloud service is needed for this mode.
- **Online presentation:** enable GitHub Pages with the included manual workflow;
  see [publishing instructions](docs/PUBLISHING.md).

## Three connected workspaces

| Workspace | Implemented interface |
| --- | --- |
| **Capture** | Global/wrist panels, leader-arm integration, web joint jogging, recording/append controls, telemetry and device settings |
| **Review** | Linked video/curves, task and quality labels, nested intervals, events, per-frame boxes, crop/export planning |
| **Inference** | Local model selection, task prompt, process ownership, live monitoring, offline policy/command/feedback comparison |

| Dataset review | Execution analysis |
| --- | --- |
| ![Review](showcase/assets/studio-review.png) | ![Policy signals](showcase/assets/studio-inference.png) |

*These screenshots use synthetic fixtures, not measured robot performance.*

## Local demonstration

Initial demo target: Linux and Python 3.12. Reuse a suitable environment or create one:

```bash
git clone https://github.com/Zane-Yang/lerobot-so101-teleop.git
cd lerobot-so101-teleop
conda create -n so101-studio python=3.12
conda activate so101-studio
python -m pip install -r requirements-demo.txt
bash scripts/start_studio.sh
```

Open **http://127.0.0.1:8765**; Ctrl+C stops the backend. First startup copies a
public config and generates a synthetic reader sample under ignored local storage.
Hardware is not auto-connected. Set `SO101_PYTHON=/path/to/python` to reuse an environment.

Default demo: joint schematic, replay and annotations. Native recording/export,
hardware, model execution and optional TCP need a compatible LeRobot environment
and the steps in [INTEGRATION.md](docs/INTEGRATION.md). This showcase does **not**
claim a complete clean-machine hardware/training installer or universal upstream compatibility.

## Tools and integration source

- `tools/audit_dataset_media.py`: read-only row/video/timestamp integrity checks.
- `tools/audit_dataset_focus.py`: focus triage; scores never automatically delete episodes.
- `tools/train_policy.py`: preview ACT or SmolVLA action-expert commands; training
  requires `--execute`, reviewed data and your own base weights/environment.
- `extensions/teleoperators/`: keyboard/gamepad CLI integration snapshots.
- `extensions/rollout/trace.py`: physical-unit selected/sent/observed signal tracing.

No private recordings, checkpoints, training curves, experiment results or run logs
are included. Speech and synthetic-scene research are deferred to later branches.

## An early real-robot milestone

This previously published ACT clip picks a wrapped candy and places it into a lid.
It shows the project's hardware origin, not a benchmark for the newer Studio or
multitask language understanding.

[![Open early SO101 ACT video](showcase/assets/legacy-video.svg)](media/demo.mp4)

## Repository map

```text
vla_workbench/      local web frontend and backend
showcase/          browser-only presentation and curated UI assets
configs/           public device example and training guidance
extensions/        explicit LeRobot integration snapshots
tools/             demo fixture, data audit and command preview
scripts/           launch entry
docs/              quickstart, architecture, integration and publishing
tests/             hardware-free release checks
media/             previously published early robot video
```

## Scope and attribution

Web gamepad is not implemented; the gamepad extension is for CLI use. Default line
geometry is an uncalibrated schematic. Optional TCP requires your model and
verified joint mapping; a five-axis arm cannot realize arbitrary six-dimensional
poses. Software stop retains the device's last target/torque and is not a hardware e-stop.

Thanks to [Hugging Face LeRobot](https://github.com/huggingface/lerobot), ACT and
SmolVLA. See [NOTICE](NOTICE) and [Apache-2.0](LICENSE).
