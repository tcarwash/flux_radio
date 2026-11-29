#!/bin/sh
# Reproducible, isolated offline build: never flash or open serial/radio.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
WORK=$(readlink -f "$ROOT/firmware/k6-aura/build/aura-fd6818b-port")
[ "$ROOT" = /storage5/dev/flux-inbox-builder-20261128 ] ||
 { echo "refusing unexpected worktree" >&2; exit 2; }
case "$WORK" in
 /storage5/dev/aura-inbox-builder-clean-*-20261128) ;;
 *) echo "refusing unexpected source checkout" >&2; exit 2 ;;
esac
[ "$(git -C "$WORK" rev-parse HEAD)" = c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac ] ||
 { echo "wrong pinned upstream" >&2; exit 2; }
mkdir -p "$ROOT/.local/inbox-build"
export CARGO_NET_OFFLINE=true
export K6_AURA_RESET_GENERATED=0
export K6_OUT="$ROOT/.local/inbox-build"
export K6_IMAGE_NAME=flux-native-inbox-sim
export K6_LIVE_SERIAL=1 K6_REMOTE_UI=1
export K6_USER_STORE=1 K6_MEMORY_BANK=1 K6_RAM0=stack
export K6_CONFIG_FSK=1 K6_FSK_RX_SERVICE=1 K6_LEAN_TXDOG=1
export K6_NATIVE_FM=0 K6_FONT_SUBSET=1 K6_RASTER_BOOT=1
export K6_SERIAL_TRANSPORT=1 K6_MODE_REGISTRY=1 K6_PACKET_MAILBOX=1
export K6_DESIGNER_SERVICE=1 K6_INBOX_HEADROOM=1 K6_NATIVE_INBOX=1
export K6_SOTTO_SERVICE=0 K6_SOTTO_RESOURCES=0 K6_SOTTO_MIC=0
cd "$ROOT"
sh firmware/k6-aura/build-fd6818b.sh
