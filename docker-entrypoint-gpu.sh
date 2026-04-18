#!/usr/bin/env bash
set -euo pipefail

# Strict GPU guard: abort container if CUDA is required but unavailable.
if [[ "${REQUIRE_GPU:-true}" == "true" ]]; then
  if ! command -v nvidia-smi >/dev/null 2>&1; then
    echo "[gpu-check] nvidia-smi not found on PATH" >&2
    exit 1
  fi
  if ! nvidia-smi --query-gpu=name --format=csv,noheader > /tmp/gpu.txt 2>&1; then
    echo "[gpu-check] nvidia-smi failed:" >&2
    cat /tmp/gpu.txt >&2
    exit 1
  fi
  echo "[gpu-check] Detected GPU(s):"
  cat /tmp/gpu.txt
  python - <<'PY'
import sys, torch
if not torch.cuda.is_available():
    print("[gpu-check] torch.cuda.is_available() == False", file=sys.stderr)
    sys.exit(1)
print(f"[gpu-check] torch CUDA OK, devices={torch.cuda.device_count()}")
PY
fi

exec "$@"
