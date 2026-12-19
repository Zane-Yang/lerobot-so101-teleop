"""Optional physical-unit action trace and non-owning web monitor for SO follower rollouts.

The selected policy action is already postprocessed by the inference engine;
this is not a normalized network tensor or the entire predicted action chunk.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any

import numpy as np


def _atomic(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_bytes(data)
    os.replace(temporary, path)


def trace_features(keys: list[str]) -> dict[str, dict[str, Any]]:
    fields = {key: {'dtype': 'float32', 'shape': (len(keys),), 'names': keys}
              for key in ('policy.action', 'command.action')}
    fields.update({key: {'dtype': 'bool', 'shape': (1,), 'names': None}
                   for key in ('trace.policy_valid', 'trace.command_valid')})
    fields.update({key: {'dtype': 'float64', 'shape': (1,), 'names': None}
                   for key in ('trace.observation_time', 'trace.send_time')})
    return fields


class RolloutTrace:
    def __init__(self, root: str | Path, keys: list[str], metadata: dict[str, Any]) -> None:
        self.root = Path(root)
        self.folder = self.root / 'workbench_live'
        self.folder.mkdir(parents=True, exist_ok=True)
        self.keys = list(keys)
        self.metadata = {'version': 1, 'kind': 'policy_rollout', **metadata,
                         'action_names': self.keys,
                         'policy_semantics': 'postprocessed selected policy target, before interpolation',
                         'reference_semantics': 'interpolated target before robot action processor',
                         'command_semantics': 'returned by robot.send_action; not measured arrival',
                         'observation_semantics': 'read before this command; following samples reflect response'}
        _atomic(self.root / 'inference_trace.json', json.dumps(self.metadata, ensure_ascii=False).encode())
        self.policy: list[float] | None = None
        self.policy_time = 0.0
        self.observation_time = 0.0
        self.last: dict[str, Any] = {}
        self.fields: dict[str, Any] = {}
        self.published = 0.0
        self.episode = 0
        self.frame = 0

    def begin_episode(self, episode: int) -> None:
        self.episode, self.frame, self.policy = episode, 0, None

    def observe(self) -> None:
        self.observation_time = time.monotonic()

    def selected(self, values: Any) -> None:
        array = np.asarray(values, dtype=float).reshape(-1)
        self.policy = array.tolist() if len(array) == len(self.keys) and np.isfinite(array).all() else None
        self.policy_time = time.monotonic()

    def dispatched(self, reference: dict[str, Any], sent: Any, observation: dict[str, Any]) -> None:
        now = time.monotonic()
        def vector(source: Any) -> list[float] | None:
            if not isinstance(source, dict) or any(k not in source for k in self.keys):
                return None
            values = [float(source[k]) for k in self.keys]
            return values if np.isfinite(values).all() else None
        command = vector(sent)
        state = vector(observation)
        self.fields = {
            'policy.action': np.asarray(self.policy or [0.0] * len(self.keys), dtype=np.float32),
            'command.action': np.asarray(command or [0.0] * len(self.keys), dtype=np.float32),
            'trace.policy_valid': np.asarray([self.policy is not None], dtype=bool),
            'trace.command_valid': np.asarray([command is not None], dtype=bool),
            'trace.observation_time': np.asarray([self.observation_time], dtype=np.float64),
            'trace.send_time': np.asarray([now], dtype=np.float64),
        }
        self.last = {'version': 1, 'status': 'running', 'time': time.time(),
                     'episode': self.episode, 'frame': self.frame, 'metadata': self.metadata,
                     'q': state, 'policy': self.policy, 'reference': vector(reference), 'command': command,
                     'policy_time': self.policy_time, 'send_time': now, 'observation_time': self.observation_time,
                     'cameras': self.last.get('cameras', [])}
        self.frame += 1
        if now - self.published >= 0.2:
            self.publish(observation)
            self.published = now

    def publish(self, observation: dict[str, Any] | None = None, status: str | None = None) -> None:
        if not self.last:
            return
        if observation is not None:
            import cv2
            cameras = []
            for name, value in observation.items():
                if isinstance(value, np.ndarray) and value.ndim == 3 and value.shape[-1] == 3:
                    filename = hashlib.sha256(name.encode()).hexdigest()[:16] + '.jpg'
                    ok, data = cv2.imencode('.jpg', cv2.cvtColor(value, cv2.COLOR_RGB2BGR),
                                            [cv2.IMWRITE_JPEG_QUALITY, 80])
                    if ok:
                        _atomic(self.folder / filename, data.tobytes())
                        cameras.append({'key': name, 'file': filename})
            self.last['cameras'] = cameras
        if status:
            self.last.update(status=status, time=time.time())
        _atomic(self.folder / 'state.json', json.dumps(self.last, ensure_ascii=False, allow_nan=False).encode())

    def close(self) -> None:
        self.publish(status='stopped')
