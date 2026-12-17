#!/usr/bin/env bash
# Build ONLY. Never flashes. Opt-in stacked strict slow preflight + guarded fast writes.
set -euo pipefail
export K6_OUT="${K6_OUT:-$HOME/flux-bench/ssb-exciter-fast-20261217/out}"
export K6_SSB_EXCITER_FAST_BENCH=1
exec "$(dirname "$0")/k6_build_ssb_exciter_lab.sh"
