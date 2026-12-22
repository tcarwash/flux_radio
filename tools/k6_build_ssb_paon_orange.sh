#!/usr/bin/env bash
# Build only: PA-on SSB lab image for the Orange (FD6818, 0x4819). Never contacts a radio.
set -euo pipefail
cd "$(dirname "$0")/.."
export K6_OUT="${K6_OUT:-$HOME/flux-bench/ssb-paon-orange/out}"
export K6_AURA_RESET_GENERATED=1
export K6_AURA_FEATURES=blowfang-host,lean,spilib,txdog-quiet
export K6_PA_BIAS_BENCH=0 K6_SSB_EXCITER_BENCH=1 K6_SSB_EXCITER_FAST_BENCH=1 K6_SSB_PAON_BENCH=1 K6_SSB_CHIP=4819
export K6_CHANNEL_PAGE=0 K6_DESIGNER_SERVICE=0 K6_IQ_PAGE=0
export K6_LEAN_TXDOG=1 K6_LIVE_SERIAL=1 K6_MEMORY_BANK=1 K6_NATIVE_INBOX=1 K6_NATIVE_FM=0
export K6_OTA_SERVICE=0 K6_RAM0=stack K6_REMOTE_UI=1 K6_SCAN_SERVICE=0
export K6_SERIAL_IQ=0 K6_SERIAL_LAB=0 K6_SERIAL_TRANSPORT=1 K6_SETTINGS_PAGE=0
export K6_SOTTO_SERVICE=0 K6_SYSTEM_INSTALL=0 K6_USER_STORE=1
exec bash firmware/k6-aura/build-fd6818.sh
