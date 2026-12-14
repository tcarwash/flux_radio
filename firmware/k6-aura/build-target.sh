#!/bin/sh
# Target-aware Flux firmware build entry point.
# Resolves target metadata from config/k6-targets.json and fails closed on
# planned or unpinned targets (e.g., k6-fd6818, uv21-generic).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)

TARGET=${K6_TARGET:-k6-fd6818b}
if [ "${1:-}" = "--target" ]; then
  if [ -z "${2:-}" ]; then
    echo "Usage: $0 [--target TARGET_ID]" >&2
    exit 2
  fi
  TARGET=$2
  shift 2
fi

META=$(PYTHONPATH="$ROOT/tools" python3 "$ROOT/tools/k6_targets.py" --target "$TARGET" --json)
TARGET_ID=$(printf '%s' "$META" | python3 -c 'import json,sys; print(json.load(sys.stdin)["target_id"])')
STATUS=$(printf '%s' "$META" | python3 -c 'import json,sys; print(json.load(sys.stdin)["status"])')
BUILD_SCRIPT=$(printf '%s' "$META" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("build_script") or "")')

if [ -z "$BUILD_SCRIPT" ]; then
  echo "Target '$TARGET_ID' (status: $STATUS) has no build script yet; failing closed." >&2
  exit 1
fi

SCRIPT_PATH="$ROOT/$BUILD_SCRIPT"
if [ ! -x "$SCRIPT_PATH" ]; then
  echo "Build script not executable or missing: $SCRIPT_PATH" >&2
  exit 1
fi

export K6_TARGET="$TARGET_ID"
exec "$SCRIPT_PATH" "$@"
