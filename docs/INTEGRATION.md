# Integration status / 集成范围

This is an engineering showcase with a lightweight CPU demonstration. A complete
one-command hardware/training installer is deferred.

| Capability | Release status | Additional requirements |
| --- | --- | --- |
| Joint UI demonstration | Included | `requirements-demo.txt` |
| Synthetic dual-view replay / annotations | Included | Same requirements |
| Existing LeRobot v3 reader | Included | Valid video/frame metadata |
| Follower / leader / real cameras | Integration code | Compatible LeRobot, Feetech, serial permissions and your calibration |
| Native recording / actual export | Integration code | Compatible native dataset writer |
| ACT / SmolVLA command preview | Included | Training requires `--execute`, reviewed data and matching environment |
| Inference / live monitor | Integration code | Compatible rollout CLI and trace hooks |
| TCP / tool-relative control | Optional | External model, kinematics dependency and verified joint/TCP mapping |
| Browser gamepad | Not implemented | Gamepad source is CLI-only |

## Framework compatibility

The laboratory tree identifies as LeRobot 0.6.1 with local modifications. Its
exact base commit could not be established from the workspace copy, so this
release does not invent a tested upstream pin. An arbitrary PyPI/GitHub revision
is not guaranteed to reproduce every hardware path.

Use a compatible editable LeRobot environment; optionally point to its `src`:

```bash
export LEROBOT_SRC=/path/to/compatible-lerobot/src
export SO101_PYTHON=/path/to/your/environment/bin/python
python tools/check_runtime.py
bash scripts/start_studio.sh
```

Use `SMOLVLA_PYTHON` or `policy_pythons.smolvla` for a separate policy interpreter.
The public release does not require a fixed conda environment name or home path.

Relevant APIs:

- `lerobot.datasets.LeRobotDataset.create` / `.resume`, v3 metadata, PyAV and
  `lerobot.configs.video.RGBEncoderConfig`.
- `lerobot.robots.so_follower`, `lerobot.teleoperators.so_leader`, six named state
  channels and compatible servo calibration/normalization.
- `lerobot.scripts.lerobot_rollout` flags assembled in
  `vla_workbench/inference_manager.py`; verify with your installed CLI.
- `extensions/rollout/trace.py` must be integrated around observe/select/send.
  A legacy `action` column is not assumed to be a sent command or measured state.

Source snapshots in `extensions` are for review/manual integration, not a blind
overwrite installer. Private RTC variants, the complete modified framework and
experiment records are not included.

## Device configuration

Configure your own serial ports, calibration IDs, cameras and model directory.
The example contains no owner's USB by-path, joint offsets or verification
fingerprints. Default speed is low. Camera/display order does not change feature
identity.

TCP is disabled by default. To enable an external robot model, set
`kinematics.enabled=true`, its model path/site and verify mapping. No scene-lab
assets or robot meshes are included. Default line geometry is a schematic.
Software stop retains the last device target/torque; it is not a hardware e-stop.

## Training command templates

```bash
python tools/train_policy.py --policy act \
  --dataset-root /path/to/reviewed/train --output /path/to/new/run
python tools/train_policy.py --policy smolvla \
  --dataset-root /path/to/reviewed/train --output /path/to/new/run \
  --pretrained /path/to/pretrained_smolvla
```

These print commands only. Add `--execute` when training is intended. The small
SmolVLA entry adapts camera features; still verify normalization, action units,
camera identity and policy compatibility. Joint LoRA experiments are deferred.

## Public real rollout

One explicitly authorized, sanitized real inference record is bundled for static
replay without weights. It is separate from the generated local synthetic fixture.
See [PUBLIC_REPLAY.md](PUBLIC_REPLAY.md) for evidence and online/local differences.
