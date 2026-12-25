![SO-101 VLA Lab · ACT and SmolVLA on a 6 GB laptop GPU](media/lab.svg)

<div align="center">

**[▶ Open interactive robot replay](https://zane-yang.github.io/lerobot-so101-teleop/)**　·　[中文](README.zh-CN.md)　·　[LoRA study](experiments/)　·　[Quickstart](docs/QUICKSTART.md)

</div>

I built a dual-camera SO-101 workbench on LeRobot to collect demonstrations, tune policies and inspect why a grasp misses. The header plots the real shoulder-pan command and feedback from the clip below.

<div align="center">
<a href="https://zane-yang.github.io/lerobot-so101-teleop/"><img src="media/duck-rollout.gif" width="800" alt="Global and wrist cameras during the same 11 seconds"></a>
<br>
<sub>LEFT · GLOBAL　 /　 RIGHT · WRIST　　|　　SmolVLA · LoRA r16 · RTC　　|　　0–11 s · real time</sub>
</div>

The duck leaves the pouch and the gripper opens over the mat at about 9 s. The [full 40.23 s recording](docs/PUBLIC_REPLAY.md) also shows retries and a human adjustment. The process exited abnormally. This is a single run.

[Full global video](showcase/recordings/rollout_20261128_133107_214ae2/global.mp4) ·
[Full wrist video](showcase/recordings/rollout_20261128_133107_214ae2/wrist.mp4)

## From demonstrations to deployment

| 01 · Capture | 02 · Review | 03 · Train | 04 · Diagnose |
| --- | --- | --- | --- |
| 512 raw episodes across four tasks | 182,015 paired frames at 30 Hz before filtering | ACT and SmolVLA on 6 GB VRAM | Compare selected actions, sent targets and joint feedback |
| [Teleoperation](extensions/teleoperators/) | [Media checks](tools/audit_dataset_media.py) | [LoRA recipe](training/hat_lora.py) | [Tracking metrics](evaluation/tracking.py) |

## Does increasing language LoRA rank help both tasks?

In a separate experiment, the robot moves a red hat between a lid and a mat in both directions. With vision, connector and action ranks fixed at 32, raising text rank from 32 to 64 reduced mean mat-to-lid validation loss from 0.21643 to 0.21116 across the last five shared checkpoints. Lid-to-mat loss barely changed. One run per setting leaves instruction grounding and physical success rates open.

![Adapter ranks and fully tuned projections](media/adapters.svg)

![Red hat validation curves](experiments/hat.png)

[Protocol and limitations](experiments/) · [LoRA module selection](training/hat_lora.py) · [Per-task evaluation](evaluation/task_loss_metrics.py)

## Did the arm follow the command?

Run `python evaluation/tracking.py --lag 1` from the repository root to compare reference, sent target and observed joints on the public duck rollout. Only Python is needed. [Inspect the calculation](evaluation/tracking.py).

## VLA Studio

Built on Hugging Face LeRobot. My work covers teleoperation adapters, dataset review, tuning configurations and deployment diagnostics. ACT, SmolVLA and RTC come from upstream. The online workbench supports frame stepping, linked charts and browser-local labels. Capture and policy execution require the local backend. [Public recording details](docs/PUBLIC_REPLAY.md)

[![VLA Studio · interactive replay](showcase/assets/studio-replay.png)](https://zane-yang.github.io/lerobot-so101-teleop/)

| Workspace | Implemented interface |
| --- | --- |
| **Capture** | Global/wrist panels, leader-arm integration, web joint jogging, recording/append controls, telemetry and device settings |
| **Review** | Linked video/curves, task and quality labels, nested intervals, events, per-frame boxes, crop/export planning |
| **Inference** | Local model selection, task prompt, process ownership, live monitoring, offline policy/command/feedback comparison |

| Dataset review | Execution analysis |
| --- | --- |
| ![Review](showcase/assets/studio-review.png) | ![Policy signals](showcase/assets/studio-inference.png) |

*Review and inference screenshots use the same real public record; they are not a success-rate benchmark.*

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

The release includes one replay dataset and aggregate validation metrics. Training datasets, checkpoints and run logs stay private.

## An early real-robot milestone

This previously published ACT clip picks a wrapped candy and places it into a lid.
It shows the project's hardware origin, not a benchmark for the newer Studio or
multitask language understanding.

[![Open early SO101 ACT video](showcase/assets/legacy-video.svg)](media/demo.mp4)

## Repository map

```text
vla_workbench/      local web frontend and backend
training/          SmolVLA LoRA
evaluation/        task loss and tracking metrics
experiments/       ablation report and plot
showcase/          static replay transport, one public run and screenshots
configs/           public device example and training guidance
extensions/        explicit LeRobot integration snapshots
tools/             demo fixture, data audit and command preview
scripts/           launch entry
docs/              quickstart, architecture, integration and publishing
tests/             hardware-free release checks
media/             looping README GIF and early published video
```

## Scope and attribution

Web gamepad is not implemented; the gamepad extension is for CLI use. Default line
geometry is an uncalibrated schematic. Optional TCP requires your model and
verified joint mapping; a five-axis arm cannot realize arbitrary six-dimensional
poses. Software stop retains the device's last target/torque and is not a hardware e-stop.

Thanks to [Hugging Face LeRobot](https://github.com/huggingface/lerobot), ACT and
SmolVLA. See [NOTICE](NOTICE) and [Apache-2.0](LICENSE).
