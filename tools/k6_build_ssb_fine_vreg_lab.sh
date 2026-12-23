#!/usr/bin/env bash
# Build only, a fresh independent VREG field isolation with full readback per write.
set -euo pipefail
export K6_OUT="${K6_OUT:-$HOME/flux-bench/ssb-fine-vreg-20261217/out}"
export K6_SSB_FINE_VREG_BENCH=1
export K6_SSB_EXCITER_FAST_BENCH=0
exec "$(dirname "$0")/k6_build_ssb_exciter_lab.sh"
