#!/usr/bin/env bash
set -euo pipefail
STUDIO_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec bash "$STUDIO_DIR/../scripts/start_studio.sh" "$@"
