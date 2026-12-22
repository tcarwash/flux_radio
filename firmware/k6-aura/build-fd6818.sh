#!/bin/sh
# Build the Flux firmware for the original FD6818 (0x4819, OrangeK6) target.
# Stages an isolated workspace so build/aura-fd6818b-port and apply-*.py stay untouched.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
WORK_REAL=${K6_AURA_WORK:-"$HERE/build/aura-fd6818-port"}
OUT_REAL=${K6_OUT:-"$HERE/out-fd6818"}

# Validate Orange FSK gates up front before staging or cloning.
if [ "${K6_FSK_RX_SERVICE:-1}" = 0 ] && [ -z "${K6_ORANGE_FSK+x}" ]; then
  K6_ORANGE_FSK=0
else
  K6_ORANGE_FSK="${K6_ORANGE_FSK:-1}"
fi
case "$K6_ORANGE_FSK" in 0|1) ;; *) echo "K6_ORANGE_FSK must be 0 or 1" >&2; exit 1 ;; esac
if [ "$K6_ORANGE_FSK" = 1 ]; then
  K6_ORANGE_FSK_TX="${K6_ORANGE_FSK_TX:-1}"
else
  K6_ORANGE_FSK_TX="${K6_ORANGE_FSK_TX:-0}"
fi
case "$K6_ORANGE_FSK_TX" in 0|1) ;; *) echo "K6_ORANGE_FSK_TX must be 0 or 1" >&2; exit 1 ;; esac
if [ "$K6_ORANGE_FSK_TX" = 1 ] && [ "$K6_ORANGE_FSK" != 1 ]; then
  echo "K6_ORANGE_FSK_TX requires K6_ORANGE_FSK=1" >&2
  exit 1
fi
export K6_ORANGE_FSK K6_ORANGE_FSK_TX

STAGE=$(mktemp -d "${TMPDIR:-/tmp}/flux-fd6818-stage.XXXXXX")
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$OUT_REAL" "$STAGE/firmware/k6-aura/build"
for entry in "$ROOT"/*; do
  name=$(basename "$entry")
  [ "$name" = "firmware" ] && continue
  ln -s "$entry" "$STAGE/$name"
done
mkdir -p "$STAGE/firmware"
for entry in "$ROOT/firmware"/*; do
  name=$(basename "$entry")
  [ "$name" = "k6-aura" ] && continue
  ln -s "$entry" "$STAGE/firmware/$name"
done
for entry in "$HERE"/*; do
  name=$(basename "$entry")
  case "$name" in
    build|out-*) continue ;;
    *.py|*.sh|*.patch|*.inc) cp "$entry" "$STAGE/firmware/k6-aura/$name" ;;
    *) ln -s "$entry" "$STAGE/firmware/k6-aura/$name" ;;
  esac
done

if [ -d "$HERE/build/aura-fd6818b-port/.git" ] && [ -z "${AURA_REPO:-}" ]; then
  export AURA_REPO="$HERE/build/aura-fd6818b-port"
fi

# Materialize WORK_REAL as a real directory before linking into STAGE; git clone
# refuses to clone through an existing dangling symlink.
if [ ! -d "$WORK_REAL/.git" ]; then
  rm -rf "$WORK_REAL"
  mkdir -p "$(dirname "$WORK_REAL")"
  python3 "$ROOT/tools/k6_toolchain.py" "$WORK_REAL" >/dev/null
  REPO=${AURA_REPO:-https://github.com/sophiel-meow/bf-k61-firmware-aura}
  REV=${AURA_FD6818B_REV:-c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac}
  git clone -q "$REPO" "$WORK_REAL"
  git -C "$WORK_REAL" checkout -q --detach "$REV"
fi
rm -f "$STAGE/firmware/k6-aura/build/aura-fd6818b-port"
ln -s "$WORK_REAL" "$STAGE/firmware/k6-aura/build/aura-fd6818b-port"

export K6_AURA_FEATURES="${K6_AURA_FEATURES:-blowfang-host,lean,spilib,txdog-quiet}"
export K6_AURA_WORK="$STAGE/firmware/k6-aura/build/aura-fd6818b-port"
export K6_OUT="$OUT_REAL"
export K6_IMAGE_NAME="${K6_IMAGE_NAME:-flux-fd6818}"
if [ "$K6_ORANGE_FSK" = 1 ]; then
  export K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-1}"
  export K6_LEAN_TXDOG="${K6_LEAN_TXDOG:-1}"
  if [ "$K6_LEAN_TXDOG" = 1 ]; then
    export K6_CONFIG_FSK="${K6_CONFIG_FSK:-1}"
  else
    export K6_CONFIG_FSK="${K6_CONFIG_FSK:-0}"
  fi
  # Same serial transport and native-FM gates as the B-chip Data pack. Without them the
  # generated tree lacks crc16_xmodem_from (cps/frame.rs) and the native Inbox RAM0 gate fails.
  export K6_SERIAL_TRANSPORT="${K6_SERIAL_TRANSPORT:-1}"
  export K6_NATIVE_FM="${K6_NATIVE_FM:-0}"
else
  export K6_CONFIG_FSK=0
  export K6_FSK_RX_SERVICE=0
fi
export K6_PA_BIAS_BENCH=0
export K6_LIVE_SERIAL="${K6_LIVE_SERIAL:-1}"
export K6_REMOTE_UI="${K6_REMOTE_UI:-1}"
export K6_AURA_RESET_GENERATED="${K6_AURA_RESET_GENERATED:-1}"

sh "$STAGE/firmware/k6-aura/build-fd6818b.sh" "$@"
