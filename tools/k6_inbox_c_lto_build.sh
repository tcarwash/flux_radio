#!/bin/sh
# Offline, reproducible native Inbox+TIM17 full-feature C-LTO size benchmark.
# Does not open serial, flash hardware, erase SPI, or edit Flux main checkout.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
WORK="$ROOT/firmware/k6-aura/build/aura-fd6818b-port"
REV=c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac
[ -d "$WORK/.git" ] &&
[ "$(git -C "$WORK" rev-parse HEAD)" = "$REV" ] &&
[ -z "$(git -C "$WORK" symbolic-ref -q --short HEAD || true)" ] ||
  { echo "Refusing reset of non-pinned/non-detached Aura generated checkout" >&2; exit 2; }
LABEL="${1:-full-c-lto}"
case "$LABEL" in *[!a-z0-9-]*|'') echo "Invalid output label" >&2; exit 2 ;; esac
export CARGO_NET_OFFLINE=true K6_AURA_RESET_GENERATED=1
export K6_OUT="$ROOT/.local/inbox-base-cost/$LABEL"
export K6_IMAGE_NAME="flux-inbox-base-$LABEL"
export K6_C_LTO="${K6_C_LTO:-2}"
export K6_RASTER_PAGE_RENDER_OPT="${K6_RASTER_PAGE_RENDER_OPT:-0}"
export K6_RASTER_PACKBITS="${K6_RASTER_PACKBITS:-0}"
export K6_TEXT_DRAW_ITER_OPT="${K6_TEXT_DRAW_ITER_OPT:-0}"
export K6_LIVE_SERIAL=1 K6_REMOTE_UI=1 K6_USER_STORE=1 K6_MEMORY_BANK=1
export K6_RAM0=stack K6_CONFIG_FSK="${K6_CONFIG_FSK:-1}"
export K6_FSK_RX_SERVICE=1 K6_LEAN_TXDOG=1 K6_NATIVE_FM=0
export K6_FONT_SUBSET=1 K6_RASTER_BOOT="${K6_RASTER_BOOT:-1}"
export K6_SERIAL_TRANSPORT=1 K6_MODE_REGISTRY=1 K6_PACKET_MAILBOX=1
export K6_DESIGNER_SERVICE=1 K6_INBOX_HEADROOM=1 K6_NATIVE_INBOX=1
export K6_INBOX_SERIAL_TEST="${K6_INBOX_SERIAL_TEST:-0}"
export K6_INBOX_LED_BREATHE=0 K6_INBOX_TIM3_PWM=0 K6_INBOX_TIM17_PWM=1
export K6_SOTTO_SERVICE=0 K6_SOTTO_RESOURCES=0 K6_SOTTO_MIC=0
mkdir -p "$K6_OUT"
cd "$ROOT"
if sh firmware/k6-aura/build-fd6818b.sh > "$K6_OUT/build.log" 2>&1; then
  stat -c 'image_bytes %s' "$K6_OUT/$K6_IMAGE_NAME.bin"
  cat "$K6_OUT/ram0-layout.json"
else
  rc=$?
  tail -20 "$K6_OUT/build.log"
  if [ -f "$K6_OUT/size.txt" ]; then
    awk '$1==".vector_table" || $1==".text" || $1==".rodata" || $1==".k6_id" || $1==".data" || $1==".gnu.sgstubs" {n+=$2} END {print "linked_image_bytes", n+0, "free", 122880-n}' "$K6_OUT/size.txt"
  fi
  exit "$rc"
fi
