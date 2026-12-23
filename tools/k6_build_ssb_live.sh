#!/usr/bin/env bash
# Build only: live-microphone SSB lab image. k6_build_ssb_live.sh 4829|4819. Never contacts a radio.
set -euo pipefail
cd "$(dirname "$0")/.."
export K6_SSB_MIC=1 K6_SSB_PAON_BENCH=1 K6_SSB_EXCITER_FAST_BENCH=1 K6_SSB_CHIP="${1:?4829 or 4819}"
export K6_OUT="${K6_OUT:-$HOME/flux-bench/ssb-live/out-$1}"
[ "$1" = 4819 ] && exec bash tools/k6_build_ssb_paon_orange.sh
exec bash tools/k6_build_ssb_exciter_lab.sh
