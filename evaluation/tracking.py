"""Joint-wise tracking diagnostics on the public episode. No ML runtime needed."""

import argparse
import json
from pathlib import Path
from statistics import mean
from math import sqrt

SAMPLE = (
    Path(__file__).resolve().parents[1]
    / "showcase/recordings/rollout_20261128_133107_214ae2/episode.json"
)


def metrics(episode, lag):
    trace = episode["inference"]
    for axis, name in enumerate(episode["joint_names"]):
        clamp = [
            abs(a[axis] - b[axis])
            for a, b in zip(trace["reference"], trace["command"])
            if a is not None and b is not None
        ]
        errors = [
            (a[axis] - b[axis]) ** 2
            for a, b in zip(trace["command"], episode["q"][lag:])
            if a is not None and b is not None
        ]
        yield name, trace["units"][axis], mean(clamp), sqrt(mean(errors)), len(errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lag", type=int, choices=range(31), default=1)
    args = parser.parse_args()
    print(
        "axis                 units    reference-command MAE   command-state RMSE   pairs"
    )
    for name, unit, mae, rmse, count in metrics(
        json.loads(SAMPLE.read_text()), args.lag
    ):
        print(f"{name:20} {unit:8} {mae:23.3f} {rmse:20.3f} {count:7}")
