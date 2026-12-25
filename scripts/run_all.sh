#!/usr/bin/env sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(dirname "$SCRIPT_DIR")
cd "$REPO_ROOT"

exec python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port "${QUALITY_GATEWAY_API_PORT:-8001}"
