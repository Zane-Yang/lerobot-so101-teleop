#!/usr/bin/env bash
set -euo pipefail
REPO_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
STUDIO_PYTHON=${SO101_PYTHON:-python}
cd "$REPO_DIR"
if [[ ! -f vla_workbench/config.json ]]; then
  cp configs/studio.example.json vla_workbench/config.json
fi
if [[ -n "${LEROBOT_SRC:-}" ]]; then
  export PYTHONPATH="$LEROBOT_SRC${PYTHONPATH:+:$PYTHONPATH}"
fi
"$STUDIO_PYTHON" tools/create_demo_data.py
exec "$STUDIO_PYTHON" vla_workbench/server.py "$@"
