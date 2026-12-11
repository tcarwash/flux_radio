#!/bin/sh
# Build the Flux firmware for the FD6818B radio.
# The legacy Blowfang FSK packet modem is disabled until ported and hardware-tested.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
REPO=${AURA_REPO:-https://github.com/sophiel-meow/bf-k61-firmware-aura}
REV=${AURA_FD6818B_REV:-c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac}
WORK="$HERE/build/aura-fd6818b-port"
OUT=${K6_OUT:-"$HERE/out-fd6818b"}
FEATURES=${K6_AURA_FEATURES:-blowfang-host,fd6818b,lean,spilib,txdog-quiet}
IMAGE=${K6_IMAGE_NAME:-flux-fd6818b}
K6_THEME=${K6_THEME:-flux}
K6_TX_PROFILE=${K6_TX_PROFILE:-ce}
K6_FLUX_ART_DIR=${K6_FLUX_ART_DIR:-"$ROOT/flux-art-kit/flux-arrays"}
PYTHONPATH="$ROOT/tools" python3 -c 'import sys; from k6_feature_packs import validate_theme; validate_theme(sys.argv[1])' "$K6_THEME"
PYTHONPATH="$ROOT/tools" python3 -c 'import sys; from k6_feature_packs import validate_tx_profile; validate_tx_profile(sys.argv[1])' "$K6_TX_PROFILE"
K6_OTA_SERVICE=${K6_OTA_SERVICE:-0}
K6_SOTTO_SERVICE=${K6_SOTTO_SERVICE:-0}
export K6_THEME K6_TX_PROFILE K6_OTA_SERVICE K6_SOTTO_SERVICE
# Research opt-in: no implicit live or Scan DSP promotion. The live PTT
# lease requires the independent watchdog; original-chip stock preservation
# must not be combined with this experimental live host.
K6_REMOTE_UI=${K6_REMOTE_UI:-${K6_LIVE_SERIAL:-0}}
if [ "${K6_LIVE_SERIAL:-0}" = 1 ]; then
  case ,$FEATURES, in *,fd6818b,*) ;; *) echo "Live host requires FD6818B" >&2; exit 2;; esac
  case ,$FEATURES, in *,spilib,*) ;; *) echo "Live host requires SPI library" >&2; exit 2;; esac
  [ "${K6_FD6818_STOCK_PRESERVE:-0}" = 0 ] || { echo "Live host not qualified on original FD6818" >&2; exit 2; }
  [ "${K6_LEAN_TXDOG:-1}" = 1 ] || { echo "Live PTT requires watchdog" >&2; exit 2; }
  K6_LEAN_TXDOG=1
  export K6_LEAN_TXDOG
fi
if [ "$K6_REMOTE_UI" = 1 ]; then
  [ "${K6_LIVE_SERIAL:-0}" = 1 ] || { echo "Remote UI requires live serial" >&2; exit 2; }
fi
if [ "${K6_SCAN_DSP:-0}" = 1 ]; then
  [ "${K6_LIVE_SERIAL:-0}" = 1 ] && [ "$K6_REMOTE_UI" = 1 ] && [ "${K6_RAM0:-0}" = stack ] && [ "$K6_SOTTO_SERVICE" = 0 ] || { echo "Scan API layout requires live UI, RAM0 stack and no Sotto" >&2; exit 2; }
  case ,$FEATURES, in *,fd6818b,*) ;; *) echo "Scan API layout requires FD6818B" >&2; exit 2;; esac
fi
export K6_REMOTE_UI
# This experimental writer must never appear in an installable image.
if [ "${K6_LIVE_SYSTEM_RESEARCH:-0}" = 1 ]; then
  [ "${K6_SCAN_FFT_PAGE:-0}" = 1 ] && [ "${K6_SURF_DRAW_PAGE:-0}" = 1 ] && [ "${K6_THEME_PAGE:-0}" = 1 ] && [ "${K6_SHARED_SETTINGS_VIEW:-0}" = 1 ] && [ "${K6_LIVE_SERIAL:-0}" = 1 ] && [ "$K6_OTA_SERVICE" = 0 ] && [ "${K6_LEGACY_HOST_RUNTIME:-1}" = 0 ] || { echo "Live system provisioning requires research-only five-page profile" >&2; exit 2; }
  case ,$FEATURES, in *,spilib,*) ;; *) exit 2;; esac
fi
if [ "${K6_SHARED_SETTINGS_VIEW:-0}" = 1 ]; then
  [ "${K6_SHARED_EDITORS:-0}" = 1 ] || { echo "Shared settings view requires shared editors research" >&2; exit 2; }
fi

if [ "${K6_SHARED_EDITORS:-0}" = 1 ]; then
  [ "${K6_SHARED_SETTINGS:-0}" = 1 ] && [ "${K6_SETTINGS_FIELD_TABLE:-0}" = 1 ] || { echo "Shared editors require shared settings field-table research" >&2; exit 2; }
fi

if [ "${K6_SETTINGS_FIELD_TABLE:-0}" = 1 ]; then
  [ "${K6_SHARED_SETTINGS:-0}" = 1 ] || { echo "Field table requires shared settings research" >&2; exit 2; }
fi

if [ "${K6_SHARED_SETTINGS:-0}" = 1 ]; then
  [ "${K6_THEME_PAGE:-0}" = 1 ] || { echo "Shared settings requires five-page research profile" >&2; exit 2; }
fi

if [ "${K6_THEME_PAGE:-0}" = 1 ]; then
  [ "${K6_DESIGNER_SERVICE:-0}" = 1 ] && [ "${K6_USER_STORE:-0}" = 1 ] || { echo "Theme page requires Designer and KUL2" >&2; exit 2; }
fi

if [ "${K6_SURF_DRAW_PAGE:-0}" = 1 ]; then
  [ "${K6_FOREGROUND_PAGES:-0}" = 1 ] || { echo "SURF draw page requires foreground research profile" >&2; exit 2; }
fi

if [ "${K6_FOREGROUND_PAGES:-0}" = 1 ]; then
  [ "${K6_CHANNEL_PAGE:-0}" = 1 ] && [ "${K6_SETTINGS_PAGE:-0}" = 1 ] || { echo "Foreground pages require channel and settings pages" >&2; exit 2; }
fi

if [ "${K6_SCAN_FFT_PAGE:-0}" = 1 ]; then
  [ "${K6_SCAN_DSP:-0}" = 1 ] && [ "${K6_SYSTEM_INSTALL:-0}" = 1 ] && [ "${K6_IQ_PAGE:-0}" = 0 ] || { echo "FFT page requires Scan DSP and system installer, no legacy IQ page" >&2; exit 2; }
  case ,$FEATURES, in *,lean,*) ;; *) echo "FFT page requires lean stack layout" >&2; exit 2;; esac
fi

# Inbox recovery is experimental and only enabled on the protected Scan/live
# profile; API26/27 are admitted together, not as unsupported ABI holes.
if [ "${K6_NATIVE_INBOX:-0}" = 1 ]; then
  [ "${K6_SCAN_DSP:-0}" = 1 ] && [ "${K6_USER_STORE:-0}" = 1 ] && [ "${K6_COMPACT_UI:-0}" = 1 ] || { echo "Inbox requires Scan DSP, KUL2 and compact UI" >&2; exit 2; }
fi
if [ "${K6_INBOX_TIM17_PWM:-0}" = 1 ]; then
  [ "${K6_NATIVE_INBOX:-0}" = 1 ] && [ "${K6_INBOX_LED_BREATHE:-0}" = 0 ] && [ "${K6_INBOX_TIM3_PWM:-0}" = 0 ] || { echo "TIM17 LED PWM needs native Inbox and exclusive LED mode" >&2; exit 2; }
fi

# Explicit, experimental and reversible size profile. Require pristine
# generated source for non-reversible page renderer optimizations.
case "${K6_COMPACT_UI:-0}:${K6_RASTER_PACKBITS:-0}" in
  0:0|1:0|1:1) ;;
  *) echo "Invalid compact UI / PackBits profile" >&2; exit 2 ;;
esac
case "${K6_C_LTO:-0}" in 0|1|2) ;; *) echo "Invalid C LTO profile" >&2; exit 2;; esac
if [ "${K6_COMPACT_UI:-0}" = 1 ]; then
  [ "${K6_FONT_SUBSET:-0}" = 1 ] || { echo "Compact UI requires font subset" >&2; exit 2; }
  [ "${K6_RASTER_PACKBITS:-0}" = 0 ] || [ "${K6_RASTER_BOOT:-0}" = 1 ] || { echo "PackBits requires raster boot" >&2; exit 2; }
fi

# Generated Scan overlays are intentionally applied only to clean Aura source.
# Refuse reusing a previous Scan generation rather than silently changing ABI.

case "$FEATURES" in
  *[!a-zA-Z0-9_,-]*) echo "Use a comma-separated list of Cargo features." >&2; exit 1 ;;
esac
case ",$FEATURES," in
  *,pager-explore,*|*,pager-only,*|*,voice-explore,*|*,explore,*)
    echo "Standalone Explore/pager firmware is reference-only. Use the Flux host and catalog modules." >&2
    exit 1
    ;;
esac
case ",$FEATURES," in
  *,blowfang-host,*) ;;
  *) echo "FD6818B builds require the blowfang-host feature." >&2; exit 1 ;;
esac

# Fail before cloning or applying overlays; propagate one executable to all helpers.
K6_CARGO=$(python3 "$ROOT/tools/k6_toolchain.py" "$WORK")
CARGO="$K6_CARGO"
PATH="$(dirname "$K6_CARGO"):${PATH:-}"
export K6_CARGO CARGO PATH

if [ ! -d "$WORK/.git" ]; then
  git clone -q "$REPO" "$WORK"
  git -C "$WORK" checkout -q --detach "$REV"
fi
[ "$(git -C "$WORK" rev-parse HEAD)" = "$REV" ] || {
  echo "checkout at $WORK is not pinned to $REV; preserve it and choose another AURA_FD6818B_REV" >&2
  exit 1
}
# Do not partially reapply late optimizations onto an old generated tree.
if [ -f "$WORK/src/app/pager.rs" ] && { [ "${K6_COMPACT_UI:-0}" = 1 ] || [ -f "$WORK/src/ui/compact_text.rs" ]; }; then
  echo "Compact UI requires a clean pinned generated Aura checkout" >&2; exit 2
fi
if [ -f "$WORK/src/app/pager.rs" ] && grep -q 'pub scan_iq:' "$WORK/src/app/pager.rs"; then
  echo "Generated Aura already contains Scan DSP overlays; use a clean pinned checkout (preserve the old build)." >&2
  exit 2
fi
if [ ! -f "$WORK/src/app/pager.rs" ]; then
  git -C "$WORK" apply "$HERE/aura-pager.patch"
  git -C "$WORK" apply "$HERE/aura-pager-fd6818b.patch"
fi
if ! grep -q 'read_bytes_checked' "$WORK/src/drivers/norflash.rs"; then
  git -C "$WORK" apply "$HERE/aura-norflash-timeout.patch"
fi
if ! grep -q 'mod_fsk_rx_start' "$WORK/src/app/pager.rs"; then
  git -C "$WORK" apply "$HERE/aura-fd6818b-fsk-api.patch"
fi
if ! grep -q 'MOD_EXIT_TO_AURA' "$WORK/src/app/pager.rs"; then
  git -C "$WORK" apply "$HERE/aura-exit-to-aura.patch"
fi
if ! grep -q 'Two-line message for full Aura builds' "$WORK/src/ui/cps.rs"; then
  git -C "$WORK" apply "$HERE/aura-full-radio.patch"
fi
python3 "$HERE/ensure-host-feature.py" "$WORK/Cargo.toml"
if ! grep -q 'PXK6 card data uses explicit commands' "$WORK/src/cps/mod.rs"; then
  git -C "$WORK" apply "$HERE/aura-card-cable.patch"
fi
# Normalize the generated API level before reapplying older overlay scripts.
python3 "$HERE/apply-configurable-fsk.py" --reset-level
python3 "$HERE/apply-fd6818b-fsk-tx-api.py"
python3 "$HERE/apply-fd6818b-afsk-module-api.py"
python3 "$HERE/apply-fd6818b-kiss-api.py"
python3 "$HERE/apply-module-settings-api.py"
python3 "$HERE/apply-surf-vfo-b.py"
python3 "$HERE/apply-module-run-diag.py"
python3 "$HERE/apply-managed-signal-api.py"
python3 "$HERE/apply-explore-header-api.py"
python3 "$HERE/apply-explore-engine-api.py"
python3 "$HERE/apply-vfo-repeater-hint.py"
python3 "$HERE/apply-cw-bk-in-only.py"
python3 "$HERE/apply-cw-hang-timing.py"
python3 "$HERE/apply-module-power-off.py"
python3 "$HERE/apply-cardlink-stack.py"
python3 "$HERE/apply-host-module-screen.py"
python3 "$HERE/apply-explore-ui-api.py"
python3 "$HERE/apply-action-beep.py"
python3 "$HERE/apply-aprs-position-api.py"
python3 "$HERE/apply-boot-app-stack.py"
python3 "$HERE/apply-cable-stack.py"
python3 "$HERE/apply-capability-query.py"
python3 "$HERE/apply-ota-service.py"
python3 "$HERE/trim-generated-host.py"
python3 "$HERE/apply-pack-service-gates.py"
if [ "${K6_FD6818_RX_ONLY_DATA:-0}" = 1 ]; then
  [ "${K6_FSK_RX_SERVICE:-0}" = 1 ] && [ "${K6_FD6818_STOCK_PRESERVE:-0}" = 1 ] || {
    echo "Original FD6818 RX-only Data requires FSK service and stock safety guards" >&2; exit 2;
  }
  python3 "$HERE/apply-fd6818-data-rx.py"
fi
K6_SOTTO_SERVICE="$K6_SOTTO_SERVICE" python3 "$HERE/apply-sotto-service.py"
if [ "${K6_MODULE_REMOVE:-1}" = 1 ]; then
  python3 "$HERE/apply-library-erase.py"
fi
case ",$FEATURES," in
  *,blowfang-host,*)
    python3 "$HERE/apply-blowfang-host.py"
    # Restore the legacy draw sequence before focus patch on a reused checkout.
    K6_THEME=flux python3 "$HERE/apply-theme-layers.py"
    python3 "$HERE/apply-vfo-focus.py"
    python3 "$HERE/apply-theme-meter.py"
    python3 "$HERE/apply-theme-frequency.py"
    python3 "$HERE/apply-theme-layers.py"
    python3 "$HERE/apply-theme-battery.py"
    python3 "$HERE/apply-band-surf-shortcut.py"
    python3 "$HERE/apply-status-callsign.py"
    ;;
esac
python3 "$HERE/apply-host-feature-trim.py"
python3 "$HERE/apply-small-arrows.py"
python3 "$HERE/apply-tx-profile.py"
python3 "$HERE/apply-module-key-actions.py"
python3 "$HERE/apply-module-loader-init.py"
python3 "$HERE/apply-vfo-mode-runtime.py"
python3 "$HERE/apply-vfo-selector.py"
python3 "$HERE/apply-scheduled-probe.py"
python3 "$HERE/apply-designer.py"
python3 "$HERE/apply-theme-selection.py"
python3 "$HERE/apply-theme-install.py"
K6_FLUX_ART_DIR="$K6_FLUX_ART_DIR" python3 "$HERE/apply-flux-art.py"
K6_AURA_FEATURES="$FEATURES" K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-0}" python3 "$HERE/apply-flux-branding.py"
python3 "$HERE/apply-theme-splash.py"
K6_FLUX_ART_DIR="$K6_FLUX_ART_DIR" python3 "$HERE/apply-raster-boot.py"
python3 "$HERE/apply-serial-lab.py"
python3 "$HERE/apply-compact-edit.py"
python3 "$HERE/apply-compact-format.py"
python3 "$HERE/apply-compact-settings.py"

python3 "$HERE/apply-lean-txdog.py"
python3 "$HERE/apply-el-power.py"
python3 "$HERE/apply-clean-cw.py"
python3 "$HERE/apply-cw-local-tone.py"
python3 "$HERE/apply-ram0.py"
python3 "$HERE/apply-system-partition.py"
python3 "$HERE/apply-system-demo.py"
python3 "$HERE/apply-system-install.py"
python3 "$HERE/apply-channel-page.py"
python3 "$HERE/apply-settings-page.py"
python3 "$HERE/apply-compact-channel-list.py"
python3 "$HERE/apply-configurable-fsk.py"
python3 "$HERE/apply-fm-budget-gate.py"
if [ "${K6_FONT_SUBSET:-0}" = 1 ]; then python3 "$HERE/apply-font-subset.py"; fi
python3 "$HERE/apply-live-serial.py"
if [ "$K6_REMOTE_UI" = 1 ]; then python3 "$HERE/apply-remote-ui.py"; fi
if [ "${K6_NATIVE_INBOX:-0}" = 1 ]; then
  python3 "$HERE/apply-mode-registry.py"
  python3 "$HERE/apply-packet-mailbox.py"
  python3 "$HERE/apply-packet-dispatch.py"
fi
if [ "${K6_SCAN_DSP:-0}" = 1 ]; then
  python3 "$HERE/apply-scan-dsp-api.py"
  python3 "$HERE/apply-module-remote-ui.py"
fi
if [ "${K6_SCAN_FFT_PAGE:-0}" = 1 ] || [ "${K6_FOREGROUND_PAGES:-0}" = 1 ] || [ "${K6_THEME_PAGE:-0}" = 1 ]; then
  python3 "$HERE/apply-system-page-runtime.py"
fi
if [ "${K6_LIVE_SYSTEM_RESEARCH:-0}" = 1 ]; then
  python3 "$HERE/apply-system-provision-io.py"
fi
python3 "$HERE/apply-display-profile.py"
grep -q 'FD6818B FSK TBD' "$WORK/src/ui/pager.rs" || {
  echo "FD6818B overlay is missing from $WORK; inspect that checkout before building" >&2
  exit 1
}

mkdir -p "$OUT"
cp "$K6_FLUX_ART_DIR/splash.bin" "$OUT/flux-boot-logo.bin"
K6_EXPLORE_HOST=0
case ",$FEATURES," in *,blowfang-host,*) K6_EXPLORE_HOST=1 ;; esac
K6_VOICE=0
if [ "$K6_SOTTO_SERVICE" = 1 ]; then
  K6_VOICE=1
fi
K6_EXPLORE_HOST="$K6_EXPLORE_HOST" K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_PKT_YIELD=0 K6_VOICE="$K6_VOICE" K6_CB=spi \
  K6_OUT="$OUT/c-build" sh "$ROOT/tools/k6_build.sh"
mkdir -p "$WORK/lib"
cp "$OUT/c-build/libsotto_k6.a" "$WORK/lib/libsotto_k6.a"
if [ "${K6_PLUGIN_LTO:-0}" = 1 ]; then
  [ "${K6_C_LTO:-0}" = 2 ] || { echo "Plugin LTO requires C LTO=2" >&2; exit 2; }
  cp "$WORK/lib/libsotto_k6.a" "$OUT/libsotto_k6.plugin-lto-backup.a"
  restore_plugin_lto_archive() {
    cp "$OUT/libsotto_k6.plugin-lto-backup.a" "$WORK/lib/libsotto_k6.a"
  }
  trap restore_plugin_lto_archive EXIT HUP INT TERM
  llvm-ar d "$WORK/lib/libsotto_k6.a" k6_mem.o
fi
PACK_CFG=""
if [ "${K6_LIVE_SYSTEM_RESEARCH:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_live_system_research"; fi
if [ "${K6_NATIVE_INBOX:-0}" = 1 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_mode_registry --cfg k6_packet_mailbox --cfg k6_shared_resident --cfg k6_shared_vfo_badge --cfg k6_native_inbox"
fi
if [ "${K6_INBOX_TIM17_PWM:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_inbox_tim17_pwm"; fi
if [ "${K6_LIVE_SERIAL:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_live_serial"; fi
if [ "$K6_REMOTE_UI" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_remote_ui"; fi
if [ "${K6_SCAN_DSP:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_module_remote"; fi
if [ "${K6_SCAN_FFT_PAGE:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_scan_fft_page"; fi
if [ "${K6_FOREGROUND_PAGES:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_foreground_pages"; fi
if [ "${K6_SURF_DRAW_PAGE:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_surf_draw_page"; fi
if [ "${K6_USER_STORE:-0}" = 1 ]; then
  python3 "$HERE/apply-user-store.py"
  python3 "$HERE/apply-user-restore.py"
  PACK_CFG="$PACK_CFG --cfg k6_user_store"
fi
if [ "${K6_SHARED_SETTINGS:-0}" = 1 ]; then
  python3 "$ROOT/tools/flux_settings_schema.py" --check
  python3 "$HERE/apply-shared-settings.py"
  if [ "${K6_SHARED_EDITORS:-0}" = 1 ]; then python3 "$HERE/apply-shared-settings-edit.py"; fi
  if [ "${K6_SHARED_SETTINGS_VIEW:-0}" = 1 ]; then python3 "$HERE/apply-shared-settings-view.py"; fi

fi
if [ "${K6_THEME_PAGE:-0}" = 1 ]; then
  python3 "$HERE/apply-theme-page-runtime.py"
  PACK_CFG="$PACK_CFG --cfg k6_theme_page"
fi

if [ "${K6_MEMORY_BANK:-0}" = 1 ]; then
  python3 "$HERE/apply-memory-bank.py"
  PACK_CFG="$PACK_CFG --cfg k6_memory_bank"
fi
if [ "${K6_CHANNEL_PAGE:-0}" = 1 ]; then
  { [ "${K6_RAM0:-0}" = 1 ] || { [ "${K6_RAM0:-0}" = stack ] && [ "${K6_FOREGROUND_PAGES:-0}" = 1 ]; }; } && [ "${K6_SYSTEM_INSTALL:-0}" = 1 ] && [ "${K6_SYSTEM_DEMO:-0}" = 0 ] && [ "${K6_VFO_PROBE:-0}" = 0 ] && [ "$K6_SOTTO_SERVICE" = 0 ] || { echo "Channel page requires expanded cable-only arena and installer (no resident probe/demo)" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_channel_page"
fi
if [ "${K6_SYSTEM_DEMO:-0}" = 1 ]; then
  [ "$K6_OTA_SERVICE" = 0 ] && [ "$K6_SOTTO_SERVICE" = 0 ] || { echo "System demo requires cable-only non-voice host" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_system_demo"
fi
if [ "${K6_SYSTEM_INSTALL:-0}" = 1 ]; then
  [ "$K6_OTA_SERVICE" = 0 ] && [ "$K6_SOTTO_SERVICE" = 0 ] || exit 1
  PACK_CFG="$PACK_CFG --cfg k6_system_install"
fi
case "${K6_RAM0:-0}" in
  0) ;;
  1) PACK_CFG="$PACK_CFG --cfg k6_ram0" ;;
  small) PACK_CFG="$PACK_CFG --cfg k6_ram0 --cfg k6_ram0_small" ;;
  stack) PACK_CFG="$PACK_CFG --cfg k6_ram0 --cfg k6_ram0_stack" ;;
  *) echo "invalid K6_RAM0" >&2; exit 1 ;;
esac
if [ "${K6_CONFIG_FSK:-0}" = 1 ]; then
  [ "${K6_FSK_RX_SERVICE:-0}" = 1 ] && [ "${K6_LEAN_TXDOG:-0}" = 1 ] || { echo "Config FSK requires Data and watchdog" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_config_fsk"
fi
if [ "${K6_CLEAN_CW:-0}" = 1 ]; then
  [ "${K6_LEAN_TXDOG:-0}" = 1 ] || { echo "Clean CW experiment requires TX watchdog" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_clean_cw"
fi
if [ "${K6_EL_POWER:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_el_power"; fi
if [ "${K6_LEAN_TXDOG:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_lean_txdog"; fi
if [ "${K6_HEALTH_TELEMETRY:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_health_telemetry"; fi
if [ "${K6_NATIVE_FM:-1}" = 0 ]; then PACK_CFG="$PACK_CFG --cfg k6_no_native_fm"; fi
if [ "${K6_FONT_SUBSET:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_font_subset"; fi
if [ "${K6_RASTER_BOOT:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_raster_boot"; fi
if [ "${K6_UNIFIED_BULK:-0}" = 1 ]; then
  [ "${K6_SERIAL_TRANSPORT:-0}" = 1 ] && [ "${K6_LIVE_SERIAL:-0}" = 1 ] || { echo "Unified bulk requires live serial transport" >&2; exit 2; }
  PACK_CFG="$PACK_CFG --cfg k6_unified_bulk"
fi
if [ "${K6_SERIAL_TRANSPORT:-0}" = 1 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_serial_transport"
fi
if [ "${K6_SETTINGS_PAGE:-0}" = 1 ]; then
  [ "${K6_CHANNEL_PAGE:-0}" = 1 ] || { echo "Settings page requires channel page loader" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_settings_page"
fi
if [ "${K6_IQ_PAGE:-0}" = 1 ]; then
  [ "${K6_SERIAL_IQ:-0}" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] && [ "${K6_SYSTEM_INSTALL:-0}" = 1 ] || { echo "IQ page requires expanded arena and system installer" >&2; exit 1; }
  python3 "$HERE/apply-iq-page.py"
  PACK_CFG="$PACK_CFG --cfg k6_iq_page"
fi
if [ "${K6_SERIAL_IQ:-0}" = 1 ]; then
  [ "$K6_EXPLORE_HOST" = 1 ] || { echo "Serial IQ requires Base host" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_serial_iq"
fi
if [ "${K6_SERIAL_LAB:-0}" = 1 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_serial_lab"
fi
if [ "${K6_VFO_PROBE:-0}" = 1 ] || [ "${K6_VFO_SPI_PROBE:-0}" = 1 ]; then
  [ "${K6_FSK_RX_SERVICE:-0}" = 1 ] || { echo "VFO probe requires Data" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_vfo_probe"
fi
if [ "${K6_VFO_SPI_PROBE:-0}" = 1 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_vfo_spi_probe"
fi
if [ "${K6_VFO_SELECTOR:-0}" = 1 ]; then
  [ "${K6_VFO_SPI_PROBE:-0}" = 1 ] || { echo "VFO selector requires SPI probe" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_vfo_selector"
fi
if [ "${K6_SCHEDULED_PROBE:-0}" = 1 ]; then
  [ "${K6_VFO_SELECTOR:-0}" = 1 ] || { echo "Scheduled probe requires selector" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_scheduled_probe"
fi
if [ "$K6_OTA_SERVICE" = 0 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_no_ota"
fi
if [ "${K6_DESIGNER_SERVICE:-0}" = 1 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_designer"
fi
if [ "${K6_FSK_RX_SERVICE:-0}" = 0 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_no_fsk_rx"
fi
if [ "${K6_SCAN_SERVICE:-1}" = 0 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_no_scan"
fi
case "${K6_LEGACY_HOST_RUNTIME:-1}" in
  1) ;;
  0) PACK_CFG="$PACK_CFG --cfg k6_no_legacy_host_runtime" ;;
  *) echo "Invalid legacy host runtime profile" >&2; exit 2 ;;
esac
if [ "$K6_SOTTO_SERVICE" = 0 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_no_sotto"
fi
# The 0x4819 K6 has factory SPI content overlapping the Flux store.
# Preserve ALL NOR sectors and forbid all TX during the first full-host test.
if [ "${K6_FD6818_STOCK_PRESERVE:-0}" = 1 ]; then
  case ",$FEATURES," in *,fd6818b,*) echo "Refusing FD6818B driver on original K6" >&2; exit 1 ;; esac
  python3 "$HERE/apply-fd6818-preserve.py" --source "$WORK"
  PACK_CFG="$PACK_CFG --cfg k6_fd6818_stock_preserve"
  if [ "${K6_FD6818_FLUX_STORAGE:-0}" = 1 ]; then
    PACK_CFG="$PACK_CFG --cfg k6_fd6818_flux_storage"
  fi
  if [ "${K6_FD6818_RX_ONLY_DATA:-0}" = 1 ]; then
    PACK_CFG="$PACK_CFG --cfg k6_fd6818_data_rx"
  fi
fi
if [ "${K6_NATIVE_INBOX:-0}" = 1 ]; then
  python3 "$HERE/apply-native-inbox-build.py" "$WORK"
  python3 "$HERE/apply-inbox-headroom.py" "$WORK/src/app/keys.rs" 1
fi
if [ "${K6_INBOX_TIM17_PWM:-0}" = 1 ]; then python3 "$HERE/apply-inbox-led-tim17.py" "$WORK"; fi
apply_size_ui() {
  if [ "${K6_COMPACT_UI:-0}" = 1 ]; then
    python3 "$HERE/apply-ascii-ui.py"
    python3 "$HERE/apply-compact-text.py"
    python3 "$HERE/apply-compact-text-draw-opt.py" "$WORK"
    python3 "$HERE/apply-glyph-page-share-opt.py" "$WORK"
    python3 "$HERE/apply-ui-out.py"
    if [ "${K6_RASTER_PACKBITS:-0}" = 1 ]; then
      python3 "$HERE/apply-raster-page-render-opt.py" "$WORK"
      python3 "$HERE/apply-raster-packbits.py" "$WORK"
    fi
  fi
}
apply_size_ui
if [ "${K6_EXTENDED_IDS:-0}" = 1 ]; then
  [ "${K6_USER_STORE:-0}:${K6_LIVE_V2_ONLY:-0}:${K6_CURRENT_MODULES:-0}" = 1:1:1 ] || { echo "Extended IDs require current packed V2 profile" >&2; exit 2; }
  PACK_CFG="$PACK_CFG --cfg k6_extended_ids"
  python3 "$HERE/apply-extended-object-ids.py" "$WORK"
fi
if [ "${K6_CURRENT_FSK:-0}" = 1 ]; then
  [ "${K6_CONFIG_FSK:-0}:${K6_FSK_RX_SERVICE:-0}:${K6_LIVE_SYSTEM_RESEARCH:-0}" = 1:1:1 ] || { echo "Current FSK requires configurable Data and research profile" >&2; exit 2; }
  python3 "$HERE/apply-current-fsk-api.py" "$WORK"
fi
if [ "${K6_SHARED_WEAR_LEVEL:-0}" = 1 ]; then
  python3 "$HERE/apply-shared-wear-level.py" "$WORK"
fi
if [ "${K6_THEME_V9_ONLY:-0}" = 1 ]; then
  [ "${K6_THEME_PAGE:-0}:${K6_LIVE_SYSTEM_RESEARCH:-0}" = 1:1 ] || { echo "V9-only themes require the experimental parser page" >&2; exit 2; }
  PACK_CFG="$PACK_CFG --cfg k6_theme_v9_only"
  touch "$WORK/.flux-theme-v9-only"
fi
if [ "${K6_CURRENT_MODULES:-0}" = 1 ]; then
  [ "${K6_USER_STORE:-0}:${K6_LEGACY_HOST_RUNTIME:-1}:${K6_SCAN_DSP:-0}:${K6_LIVE_SYSTEM_RESEARCH:-0}" = 1:0:1:1 ] || { echo "Current modules require packed storage, Scan and experimental system pages" >&2; exit 2; }
  python3 "$HERE/apply-current-module-api.py" "$WORK"
fi
if [ "${K6_LIVE_V2_ONLY:-0}" = 1 ]; then
  [ "${K6_LIVE_SERIAL:-0}:${K6_LEGACY_HOST_RUNTIME:-1}:${K6_SCAN_DSP:-0}:${K6_REMOTE_UI:-0}" = 1:0:1:1 ] || { echo "V2-only requires live, Scan, remote UI and no legacy runtime" >&2; exit 2; }
  python3 "$HERE/apply-live-v2-only.py" "$WORK"
fi
if [ "${K6_LIVE_SERIAL:-0}" = 1 ] && [ "${K6_LEGACY_HOST_RUNTIME:-1}" = 0 ]; then
  python3 "$ROOT/tools/k6_host_dispatch_audit.py" "$WORK/src/main.rs" "${K6_LIVE_V2_ONLY:-0}"
fi
RUST_LINK_FLAGS=$(env | awk -F= '$1=="RUSTFLAGS" { sub(/^[^=]*=/, ""); print }')
PLUGIN_LTO=$(env | sed -n 's/^K6_PLUGIN_LTO=//p')
if [ "$PLUGIN_LTO" = 1 ]; then
  C_LTO=$(env | sed -n 's/^K6_C_LTO=//p')
  [ "$C_LTO" = 2 ] || { echo "Plugin LTO requires C LTO=2" >&2; exit 2; }
  K6_CC_BIN=$(env | sed -n 's/^K6_CC=//p')
  [ -n "$K6_CC_BIN" ] || K6_CC_BIN=clang
  PLUGIN_LTO_SHIM="$OUT/c-build/k6_aeabi_mem_lto_shim.o"
  "$K6_CC_BIN" --target=thumbv6m-none-eabi -mcpu=cortex-m0 -mthumb -mfloat-abi=soft -ffreestanding -fno-builtin -ffunction-sections -fdata-sections -std=c99 -Oz -fno-lto -c "$ROOT/c/k6/k6_aeabi_mem_lto_shim.c" -o "$PLUGIN_LTO_SHIM"
  RUST_LINK_FLAGS="$RUST_LINK_FLAGS -C linker-plugin-lto -C link-arg=--icf=safe -C link-arg=$PLUGIN_LTO_SHIM"
fi
if [ -n "$PACK_CFG" ]; then
  (cd "$WORK" && K6_AURA_FEATURES="$FEATURES" K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-0}" RUSTFLAGS="$RUST_LINK_FLAGS -C link-arg=-Tlink.x$PACK_CFG" "$K6_CARGO" build --release --features "$FEATURES")
else
  (cd "$WORK" && K6_AURA_FEATURES="$FEATURES" K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-0}" "$K6_CARGO" build --release --features "$FEATURES")
fi
ELF="${CARGO_TARGET_DIR:-$WORK/target}/thumbv6m-none-eabi/release/aura"
llvm-size -A "$ELF" > "$OUT/size.txt"
FLASH=$(awk '$1==".vector_table" || $1==".text" || $1==".rodata" || $1==".gnu.sgstubs" || $1==".k6_id" || $1==".data" {n += $2} END {print n+0}' "$OUT/size.txt")
for pass in 1 2 3; do
  K6_FLASH_USED_BYTES="$FLASH" K6_AURA_FEATURES="$FEATURES" K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-0}" python3 "$HERE/apply-flux-branding.py"
  python3 "$HERE/apply-theme-splash.py"
K6_FLUX_ART_DIR="$K6_FLUX_ART_DIR" python3 "$HERE/apply-raster-boot.py"
  apply_size_ui
  if [ -n "$PACK_CFG" ]; then
    (cd "$WORK" && K6_AURA_FEATURES="$FEATURES" K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-0}" RUSTFLAGS="$RUST_LINK_FLAGS -C link-arg=-Tlink.x$PACK_CFG" "$K6_CARGO" build --release --features "$FEATURES")
  else
    (cd "$WORK" && K6_AURA_FEATURES="$FEATURES" K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-0}" "$K6_CARGO" build --release --features "$FEATURES")
  fi
  llvm-size -A "$ELF" > "$OUT/size.txt"
  NEXT_FLASH=$(awk '$1==".vector_table" || $1==".text" || $1==".rodata" || $1==".gnu.sgstubs" || $1==".k6_id" || $1==".data" {n += $2} END {print n+0}' "$OUT/size.txt")
  if [ "$NEXT_FLASH" -eq "$FLASH" ]; then
    FLASH="$NEXT_FLASH"
    break
  fi
  FLASH="$NEXT_FLASH"
  if [ "$pass" -eq 3 ]; then
    echo "Flux About flash-size metadata did not stabilize after 3 relinks" >&2
    exit 1
  fi
done
# This measurement-only profile must not produce a flashable image even if
# it fits: page21 provisioning/stack/RF acceptance are separate gates.
if [ "${K6_SCAN_FFT_PAGE:-0}" = 1 ]; then
  echo "FFT system-page research link: $FLASH bytes (no installable image)" >&2
  exit 1
fi
if [ "${K6_SCAN_DSP:-0}" = 1 ] && [ "$FLASH" -gt 122368 ]; then
  echo "Scan DSP image needs $FLASH bytes; 512-byte release reserve limits it to 122368 bytes" >&2
  exit 1
fi
if [ "$FLASH" -gt 122880 ]; then
  echo "image needs $FLASH bytes; KD32F328 application limit is 122880 bytes" >&2
  exit 1
fi
if [ "${K6_RAM0:-0}" != 0 ]; then
  python3 "$ROOT/tools/k6_ram0_audit.py" "$ELF" --mode "$K6_RAM0" > "$OUT/ram0-layout.json"
fi
llvm-objcopy -O binary "$ELF" "$OUT/$IMAGE.bin"
if [ "${K6_CHANNEL_PAGE:-0}" = 1 ]; then
  python3 "$ROOT/tools/k6_channel_page.py" "$OUT/$IMAGE.bin" "$ELF" "$OUT/channel-system.bin"
fi
if [ "${K6_SETTINGS_PAGE:-0}" = 1 ]; then
  python3 "$ROOT/tools/k6_settings_page.py" "$OUT/$IMAGE.bin" "$ELF" "$OUT/settings-system.bin"
fi
if [ "${K6_IQ_PAGE:-0}" = 1 ]; then
  python3 "$ROOT/tools/k6_iq_page.py" "$OUT/$IMAGE.bin" "$ELF" "$OUT/iq-system.bin"
fi
python3 - "$OUT/$IMAGE.bin" <<'PY'
import hashlib
from pathlib import Path
import sys
image = Path(sys.argv[1])
checksum = f"{hashlib.sha256(image.read_bytes()).hexdigest()}  {image}\n"
image.with_suffix(image.suffix + '.sha256').write_text(checksum)
print(checksum, end='')
PY
if [ "$K6_OTA_SERVICE" = 0 ]; then
  echo "Built cable-only FD6818B image with features: $FEATURES"
elif [ -n "${K6_MOD_KEY_FILE:-}" ]; then
  echo "Built keyed FD6818B image with features: $FEATURES"
else
  echo "Built unkeyed FD6818B image with features: $FEATURES; it refuses every module."
fi
