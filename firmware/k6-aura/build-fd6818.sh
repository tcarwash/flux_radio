#!/bin/sh
# Full Flux host, ORIGINAL FD6818 driver, read-only factory NOR, TX forbidden.
set -eu
HERE=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
[ -z "${K6_AURA_FEATURES:-}" ] || [ "$K6_AURA_FEATURES" = blowfang-host,lean,spilib,txdog-quiet ] || {
  echo "Original FD6818 only supports pinned host features at this stage" >&2
  exit 2
}
[ "${K6_FD6818_STOCK_PRESERVE:-1}" = 1 ] || {
  echo "FD6818 factory NOR preservation cannot be disabled" >&2
  exit 2
}
[ "${K6_NATIVE_FM:-0}" = 0 ] || {
  echo "Original FD6818 broadcast FM tuner unverified; native FM must remain hidden" >&2
  exit 2
}
[ "${K6_OTA_SERVICE:-0}" = 0 ] && [ "${K6_SOTTO_SERVICE:-0}" = 0 ] && [ "${K6_FSK_RX_SERVICE:-0}" = 0 ] || {
  echo "Unverified OTA/voice/FSK services not enabled on original FD6818" >&2
  exit 2
}
export K6_AURA_FEATURES=blowfang-host,lean,spilib,txdog-quiet
export K6_FD6818_STOCK_PRESERVE=1
export K6_OTA_SERVICE=0 K6_SOTTO_SERVICE=0 K6_FSK_RX_SERVICE=0
export K6_NATIVE_FM=0
export K6_IMAGE_NAME=flux-fd6818
export K6_OUT="$HERE/out-fd6818"
exec sh "$HERE/build-fd6818b.sh"
