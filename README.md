![SO-101 VLA Lab · ACT and SmolVLA on a 6 GB laptop GPU](media/lab.svg)

**[▶ Interactive robot replay](https://zane-yang.github.io/lerobot-so101-teleop/)**　·　[中文](README.zh-CN.md)　·　[Experiment report](experiments/)　·　[Quickstart](docs/QUICKSTART.md)

I collected **512 demonstrations** on a dual-camera SO-101, trained ACT and fine-tuned SmolVLA on a laptop with **6 GB of VRAM**. To investigate missed grasps, I built VLA Studio to align video, policy outputs, motor commands and joint feedback on one timeline.

## On the robot · From pencil case to mat

![SO-101 moves a toy duck from a pencil case to a mat, with global and wrist views side by side](media/so101-dual.gif)

**SmolVLA · LoRA r16 · RTC**　Global view on the left, wrist view on the right. The first 11 seconds play at real speed. The gripper opens over the mat around 9 s.

[Interactive replay · 40.23 s](https://zane-yang.github.io/lerobot-so101-teleop/) · [Open GIF](media/so101-dual.gif) · [Recording and signals](docs/PUBLIC_REPLAY.md) · [Early ACT demo · Candy pick and place](media/demo.mp4)

## Demonstrations and review

I recorded each tabletop transfer in both directions. The global camera captures the object and destination, while the wrist camera follows the approach, contact and release.

| Transfer | Raw episodes | Train | Validation |
| --- | ---: | ---: | ---: |
| Toy duck · Pencil case ↔ mat | 256 | 203 | 46 |
| Red hat · Lid ↔ mat | 256 | 204 | 51 |

The raw dataset contains **182,015 frames** with two 640 × 480 views at 30 Hz. Before splitting the data, I [checked frame counts and timestamps](tools/audit_dataset_media.py), [sampled image sharpness](tools/audit_dataset_focus.py) and reviewed individual episodes.

## SmolVLA · Text backbone LoRA ablation

The red-hat policy behaved differently across the two transfer directions. I increased the text adapter rank from 32 to 64 while keeping the vision, connector and action adapters at rank 32, then tracked validation loss separately for each direction.

![SmolVLA adapter ranks and fully tuned projections](media/adapters.svg)

| Text rank | Trainable parameters | Lid → mat ↓ | Mat → lid ↓ |
| ---: | ---: | ---: | ---: |
| 32 | 10.28 M | 0.20700 | 0.21643 |
| 64 | 13.55 M | 0.20704 | **0.21116** |

Averaged over the last five shared evaluations (steps 27,500–37,500), **mat-to-lid validation loss fell by 2.4%**. Lid-to-mat loss stayed nearly flat.

![Validation loss by transfer direction](experiments/hat.png)

[Protocol and analysis](experiments/) · [Module-level LoRA configuration](training/hat_lora.py) · [Per-task loss](evaluation/task_loss_metrics.py)

## VLA Studio · Tracking a command on the robot

[![VLA Studio synchronized cameras and joint traces](showcase/assets/studio-replay.png)](https://zane-yang.github.io/lerobot-so101-teleop/)

Click the chart in the [interactive replay](https://zane-yang.github.io/lerobot-so101-teleop/) to inspect the corresponding video frame. For the shoulder-pan joint in the duck recording, I measured two stages of execution.

| Signals | Metric | Value |
| --- | --- | ---: |
| Interpolated reference vs. sent target | Mean absolute error | 0.172° |
| Sent target vs. next observed position | Root mean square error | 2.644° |

Recompute all six channels from the public recording using the Python standard library.

```bash
python evaluation/tracking.py --lag 1
```

| [Dataset review](showcase/assets/studio-review.png) | [Execution analysis](showcase/assets/studio-inference.png) |
| --- | --- |
| ![Segment and event annotations](showcase/assets/studio-review.png) | ![Policy, command and observed traces](showcase/assets/studio-inference.png) |
| Trim episodes, label subtasks, mark events and draw boxes | Select a joint, adjust the observation offset and step through frames |

## Run locally

Linux · Python 3.12. The local demo includes a joint schematic, a synthetic replay and annotation tools.

```bash
git clone https://github.com/Zane-Yang/lerobot-so101-teleop.git
cd lerobot-so101-teleop
conda create -n so101-studio python=3.12
conda activate so101-studio
python -m pip install -r requirements-demo.txt
bash scripts/start_studio.sh
```

Open [localhost:8765](http://127.0.0.1:8765). For leader–follower capture, cameras and local policy execution, check device mapping, calibration and dependencies in the [integration guide](docs/INTEGRATION.md). Software stop retains the last motor target and torque. Use a hardware emergency stop for emergency shutdown.

[Architecture](docs/ARCHITECTURE.md) · [Teleoperation adapters](extensions/teleoperators/) · [Training command preview](tools/train_policy.py) · [Trace recorder](extensions/rollout/trace.py)

Built on [Hugging Face LeRobot](https://github.com/huggingface/lerobot) with upstream ACT, SmolVLA and RTC. My contributions cover teleoperation, dataset review, module-level fine-tuning and execution diagnostics. The repository includes one dual-camera rollout and aggregate validation metrics. Training datasets and weights remain local.

[Apache-2.0](LICENSE) · [NOTICE](NOTICE)
