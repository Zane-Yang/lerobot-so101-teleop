#!/usr/bin/env python3
"""Report optional integration modules. Does not open devices or load policies."""
import importlib.metadata
import importlib.util
import json
import os
import sys

if os.environ.get('LEROBOT_SRC'):sys.path.insert(0,os.environ['LEROBOT_SRC'])
result={'python':sys.version.split()[0],'source_override':bool(os.environ.get('LEROBOT_SRC')),'modules':{}}
for module in ['lerobot','lerobot.datasets','lerobot.rollout.trace','lerobot.scripts.lerobot_rollout','mujoco','feetech_servo_sdk']:
    try:result['modules'][module]=importlib.util.find_spec(module) is not None
    except (ModuleNotFoundError,ImportError):result['modules'][module]=False
print(json.dumps(result,indent=2))
