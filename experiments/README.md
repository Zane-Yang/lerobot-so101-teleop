# SmolVLA on SO‑101 | Does more text capacity help both directions?

The red hat starts in a lid or on a mat. In informal robot tests the dual-task policy often attempted the same direction for both prompts. A separate mat-to-lid policy sometimes completed the reverse transfer. This motivated a controlled change to the **text backbone**. These observations were not scored trials.

## Protocol

- Same red-hat split, 204 training episodes (63,324 frames), 51 validation episodes (15,458 frames). Duck data is a separate experiment with 203 training and 46 validation episodes.
- Same pretrained SmolVLA, seed 42, BF16, batch 2, initial LR 1e−4, 40k step schedule. Vision, connector and action adapters stay at rank 32. Keep α/r = 2. Five state, action and time projections are fully trainable.
- [Module selection and command](../training/hat_lora.py) · [per-task aggregation](../evaluation/task_loss_metrics.py). Each sample loss is weighted by the count of valid, non-padding action steps within its task. Overlapping windows are correlated.
- Compare all 15 shared evaluations (2,500–37,500 steps). The preserved r32 per-task series lacks step 40k, so the extra r64 point is excluded from comparisons. The summary below averages the final five shared evaluations, 27.5k through 37.5k, chosen retrospectively.

![Per-task validation loss at shared checkpoints](hat.png)

| Text rank | Trainable parameters | Lid → mat ↓ | Mat → lid ↓ |
|---|---:|---:|---:|
| 32 | 10,275,664 | 0.20700 | 0.21643 |
| 64 | 13,552,464 | 0.20704 | 0.21116 |

The extra 3.28M parameters coincided with lower mat-to-lid loss (about 2.4%) and essentially unchanged lid-to-mat loss. One seed per configuration. Neither language grounding nor higher robot success follows from this comparison. Initial object position could predict the task. A stronger test would hold the scene fixed, randomize two feasible destination prompts, then score grasp, correct placement and intervention separately.

## Reproduce the analysis

Run from the repository root. The plot uses [rounded aggregate values](hat_validation.csv) and Matplotlib. The second command prints the training recipe. Change 64 to 32 for the baseline.

```bash
python experiments/plot.py
python training/hat_lora.py --train-root train --val-root val --init-policy smolvla_base --assets smolvlm_assets --run-dir trial --language-lora-rank 64
```

Training requires the private data, local base weights and a compatible LeRobot trainer with per-task validation, PEFT rank/alpha patterns and BF16 configured. The recipe does not start training. See [integration requirements](../docs/INTEGRATION.md).

## What actually reached the robot?

Run `python evaluation/tracking.py --lag 1` on the bundled **duck** rollout. It uses only the Python standard library. Compare the interpolated reference with the target returned by the driver, then compare that target with the next observation. For shoulder pan the first MAE is 0.172° and the second RMSE is 2.644° over 1,206 command–observation pairs. These metrics have different definitions. A one-frame shift is a diagnostic choice, not a measured servo delay. The [trace recorder](../extensions/rollout/trace.py) also keeps the selected policy output separately.

The [full case record](../docs/PUBLIC_REPLAY.md) includes repeated motion, a human reset and abnormal process termination. No hardware success rate is inferred from it.
