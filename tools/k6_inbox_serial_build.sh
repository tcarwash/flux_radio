#!/bin/sh
# Reproduce the fixed-message, RAM-only native Inbox diagnostic image.
# OFFLINE BUILD ONLY. Never opens USB, serial, SDR or the physical K6.
# The generated Aura checkout will be reset; protect user main source.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
WORK="$ROOT/firmware/k6-aura/build/aura-fd6818b-port"
REV=c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac
[ -d "$WORK/.git" ] ||
  { echo 'Requires already generated, pinned Aura checkout' >&2; exit 2; }
[ "$(git -C "$WORK" rev-parse HEAD)" = "$REV" ] ||
  { echo 'Refusing unexpected generated Aura revision' >&2; exit 2; }
[ -z "$(git -C "$WORK" symbolic-ref -q --short HEAD || true)" ] ||
  { echo 'Refusing to reset Aura source on a branch' >&2; exit 2; }
# This RESET affects only the generated, detached Aura checkout.
export CARGO_NET_OFFLINE=true K6_AURA_RESET_GENERATED=1
export K6_OUT="$ROOT/.local/inbox-serial-test"
export K6_IMAGE_NAME=flux-inbox-serial-test
export K6_LIVE_SERIAL=1 K6_REMOTE_UI=1
export K6_USER_STORE=1 K6_MEMORY_BANK=1 K6_RAM0=stack
export K6_CONFIG_FSK=0 K6_FSK_RX_SERVICE=1 K6_LEAN_TXDOG=1
export K6_NATIVE_FM=0 K6_FONT_SUBSET=1 K6_RASTER_BOOT=0
export K6_SERIAL_TRANSPORT=1 K6_MODE_REGISTRY=1 K6_PACKET_MAILBOX=1
export K6_DESIGNER_SERVICE=1 K6_INBOX_HEADROOM=1 K6_NATIVE_INBOX=1
export K6_INBOX_SERIAL_TEST=1
export K6_SOTTO_SERVICE=0 K6_SOTTO_RESOURCES=0 K6_SOTTO_MIC=0
cd "$ROOT"
exec sh firmware/k6-aura/build-fd6818b.sh
