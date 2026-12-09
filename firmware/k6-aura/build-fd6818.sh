#!/bin/sh
# Full Flux original FD6818 driver, bounded KUL2 NOR and TX forbidden.
set -eu
HERE=$(CDPATH='' cd -- "$(dirname "$0")" && pwd)
# Same four shared core Cargo features as FD6818B Base, minus its RF
# selector. Feature packs are owned by the shared manifest resolver.
[ -z "${K6_AURA_FEATURES:-}" ] || [ "$K6_AURA_FEATURES" = spilib,txdog-quiet,lean,blowfang-host ] || {
  echo "Original FD6818 build requires shared Base host features, without fd6818b" >&2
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
[ "${K6_OTA_SERVICE:-0}" = 0 ] && [ "${K6_SOTTO_SERVICE:-0}" = 0 ] || {
  echo "Unverified OTA/voice services not enabled on original FD6818" >&2
  exit 2
}
case "${K6_FSK_RX_SERVICE:-0}:${K6_FD6818_RX_ONLY_DATA:-0}" in
  0:0|1:1) ;;
  *) echo "Original FD6818 Data must be explicitly RX-only or entirely disabled" >&2; exit 2 ;;
esac
export K6_AURA_FEATURES=spilib,txdog-quiet,lean,blowfang-host
export K6_FD6818_STOCK_PRESERVE=1
export K6_OTA_SERVICE=0 K6_SOTTO_SERVICE=0
export K6_FSK_RX_SERVICE=${K6_FSK_RX_SERVICE:-0}
export K6_FD6818_RX_ONLY_DATA=${K6_FD6818_RX_ONLY_DATA:-0}
export K6_NATIVE_FM=0
# Only an explicit Flux-only conversion may initialize the KUL2 library in
# 0x110000..0x190000; calibration and fonts stay protected.
case "${K6_FD6818_FLUX_STORAGE:-0}" in 0|1) ;; *) exit 2 ;; esac
if [ "${K6_FD6818_FLUX_STORAGE:-0}" = 1 ]; then
  for key in K6_USER_STORE K6_MEMORY_BANK; do
    eval "v=\${$key:-1}"
    [ "$v" = 1 ] || { echo "$key=1 required for Flux library" >&2; exit 2; }
  done
  export K6_USER_STORE=1 K6_MEMORY_BANK=1
else
  for key in K6_USER_STORE K6_MEMORY_BANK; do
    eval "v=\${$key:-0}"
    [ "$v" = 0 ] || { echo "read-only firmware requires $key=0" >&2; exit 2; }
  done
  export K6_USER_STORE=0 K6_MEMORY_BANK=0
fi
# Other storage services still gated until their exact address ranges are
# validated; never erase below 0x110000 (including RF calibration).
for key in K6_SYSTEM_INSTALL K6_CHANNEL_PAGE K6_SETTINGS_PAGE K6_IQ_PAGE K6_SERIAL_IQ K6_CONFIG_FSK; do
  eval "v=\${$key:-0}"
  [ "$v" = 0 ] || { echo "Original FD6818 requires $key=0 until NOR migration" >&2; exit 2; }
done
case "${K6_SCAN_SERVICE:-0}${K6_DESIGNER_SERVICE:-0}" in
  00|01|10|11) ;;
  *) echo "Invalid optional Scan/Designer service gate" >&2; exit 2 ;;
esac
export K6_SCAN_SERVICE=${K6_SCAN_SERVICE:-0}
export K6_DESIGNER_SERVICE=${K6_DESIGNER_SERVICE:-0}
export K6_IMAGE_NAME=flux-fd6818
export K6_OUT="$HERE/out-fd6818"
exec sh "$HERE/build-fd6818b.sh"
