#!/usr/bin/env python3
"""SmolVLA entry point: adapt camera schema to local data before policy construction."""
import json
from pathlib import Path
from dataclasses import dataclass

from lerobot.configs import FeatureType, parser
from lerobot.configs.train import TrainPipelineConfig
from lerobot.scripts.lerobot_train import train
from lerobot.utils.feature_utils import dataset_to_policy_features


@dataclass
class SmolVLATrainConfig(TrainPipelineConfig):
    eval_per_task: bool = False

    def validate(self):
        super().validate()
        if self.policy.type != 'smolvla':
            raise ValueError('This entry point supports SmolVLA only')
        if not self.resume:
            # Replace after validate resolves --policy.path and its CLI overrides.
            # Keep the downloaded checkpoint unchanged.
            info = json.loads((Path(self.dataset.root) / 'meta/info.json').read_text())
            features = dataset_to_policy_features(info['features'])
            self.policy.input_features = {k: v for k, v in features.items() if v.type != FeatureType.ACTION}
            self.policy.output_features = {k: v for k, v in features.items() if v.type == FeatureType.ACTION}


@parser.wrap()
def main(cfg: SmolVLATrainConfig):
    # Our parser already decoded the subclass; invoke the native training body.
    train.__wrapped__(cfg)


if __name__ == '__main__':
    main()
