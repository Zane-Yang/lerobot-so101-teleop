"""Optional valid-timestep-weighted diagnostics for language-conditioned policies."""

import torch


class TaskLossMetrics:
    def __init__(self, tasks):
        self.tasks = list(tasks)
        self.totals = {task: [0.0, 0.0, 0.0] for task in self.tasks}

    def add(self, labels, per_sample_loss, actions_is_pad, horizon):
        if len(labels) != len(per_sample_loss):
            raise ValueError("Task labels must match evaluation batch size")
        if actions_is_pad is None:
            weights = torch.full_like(per_sample_loss, float(horizon))
        else:
            weights = (~actions_is_pad).sum(dim=1).to(per_sample_loss.dtype)
        loss = (per_sample_loss * weights).sum() / weights.sum().clamp_min(1)
        values = per_sample_loss.detach().float().cpu().tolist()
        counts = weights.detach().float().cpu().tolist()
        for task, value, count in zip(labels, values, counts, strict=True):
            total = self.totals[task]
            total[0] += value * count
            total[1] += count
            total[2] += 1
        return loss

    def finalize(self, accelerator, device):
        totals = torch.tensor(
            [self.totals[t] for t in self.tasks], dtype=torch.float64, device=device
        )
        totals = accelerator.reduce(totals, reduction="sum").cpu().tolist()
        return {
            task: {
                "loss": values[0] / values[1],
                "valid_timesteps": int(values[1]),
                "samples": int(values[2]),
            }
            for task, values in zip(self.tasks, totals, strict=True)
            if values[1] > 0
        }
