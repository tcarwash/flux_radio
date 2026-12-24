#!/bin/sh
# Build the Flux firmware for the FD6818B radio.
# The legacy Blowfang FSK packet modem is disabled until ported and hardware-tested.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
REPO=${AURA_REPO:-https://github.com/sophiel-meow/bf-k61-firmware-aura}
REV=${AURA_FD6818B_REV:-c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac}
WORK=${K6_AURA_WORK:-"$HERE/build/aura-fd6818b-port"}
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
# Screenshots and logical UI keys are part of the standard live serial
# interface; an explicit K6_REMOTE_UI=0 still disables them for tiny builds.
K6_REMOTE_UI=${K6_REMOTE_UI:-${K6_LIVE_SERIAL:-0}}
# Remote PTT is baseline live-serial CAT, not an optional addon. A crashed
# foreground loop must not hold RF indefinitely: require the independent
# TIM14 transmitter watchdog for every live-serial firmware build.
if [ "${K6_LIVE_SERIAL:-0}" = 1 ]; then
  if [ "${K6_LEAN_TXDOG:-1}" != 1 ]; then
    echo "Live serial remote PTT requires the independent TX watchdog" >&2
    exit 1
  fi
  case ",$FEATURES," in
    *,txdog,*|*,txdog-quiet,*) ;;
    *) echo "Live serial remote PTT requires the txdog Cargo feature" >&2; exit 1 ;;
  esac
  K6_LEAN_TXDOG=1
fi
export K6_THEME K6_TX_PROFILE K6_OTA_SERVICE K6_SOTTO_SERVICE

# The local-only native Inbox is standard in Flux Base. An explicit
# K6_NATIVE_INBOX=0 is the compatibility / special-purpose opt-out.
# Keep API27, protected RAM, readable glyphs, and the proven size paths.
K6_NATIVE_INBOX=${K6_NATIVE_INBOX:-1}
if [ "$K6_NATIVE_INBOX" = 1 ]; then
  K6_MODE_REGISTRY=${K6_MODE_REGISTRY:-1}
  K6_PACKET_MAILBOX=${K6_PACKET_MAILBOX:-1}
  K6_INBOX_HEADROOM=${K6_INBOX_HEADROOM:-1}
  K6_RAM0=${K6_RAM0:-stack}
  K6_FONT_SUBSET=${K6_FONT_SUBSET:-1}
  K6_C_LTO=${K6_C_LTO:-2}
  K6_GLYPH_PAGE_SHARE_OPT=${K6_GLYPH_PAGE_SHARE_OPT:-1}
  K6_TEXT_DRAW_ITER_OPT=${K6_TEXT_DRAW_ITER_OPT:-1}
  K6_SIZE_TRIM=${K6_SIZE_TRIM:-1}
  K6_INBOX_TIM17_PWM=${K6_INBOX_TIM17_PWM:-1}
  if [ "${K6_RASTER_BOOT:-0}" = 1 ]; then
    K6_RASTER_PAGE_RENDER_OPT=${K6_RASTER_PAGE_RENDER_OPT:-1}
    K6_RASTER_PACKBITS=${K6_RASTER_PACKBITS:-1}
  fi
fi
# PA-bias envelope experiment is intentionally disabled in all ordinary builds.
# The default still blocks generic module writes to REG19 (a PA bias output).
# Opt-in requires the protected live cable path + independent TX watchdog.
K6_PA_BIAS_BENCH=${K6_PA_BIAS_BENCH:-0}
case "$K6_PA_BIAS_BENCH" in
  0) ;;
  1)
    [ "${K6_LIVE_SERIAL:-0}" = 1 ] &&
    [ "${K6_LEAN_TXDOG:-0}" = 1 ] &&
    case ",$FEATURES," in *,fd6818b,* ) true ;; *) false ;; esac &&
    case ",$FEATURES," in *,blowfang-host,* ) true ;; *) false ;; esac &&
    case ",$FEATURES," in *,spilib,* ) true ;; *) false ;; esac ||
      { echo "K6_PA_BIAS_BENCH requires live serial, FD6818B, Blowfang host, spilib and independent TX watchdog" >&2; exit 1; }
    ;;
  *) echo "K6_PA_BIAS_BENCH must be 0 or 1" >&2; exit 1 ;;
esac
export K6_PA_BIAS_BENCH
export K6_SIZE_TRIM K6_NATIVE_INBOX K6_C_LTO K6_GLYPH_PAGE_SHARE_OPT K6_TEXT_DRAW_ITER_OPT
# Validate all invariants *before* modifying the generated Aura checkout.
case "$K6_NATIVE_INBOX" in
  0) ;;
  1)
    [ "${K6_INBOX_HEADROOM:-0}" = 1 ] &&
    [ "${K6_MODE_REGISTRY:-0}" = 1 ] &&
    [ "${K6_PACKET_MAILBOX:-0}" = 1 ] &&
    [ "${K6_RAM0:-0}" = stack ] &&
    [ "${K6_FONT_SUBSET:-0}" = 1 ] &&
    [ "${K6_OTA_SERVICE:-0}" = 0 ] &&
    [ "${K6_SOTTO_RESOURCES:-0}" = 0 ] &&
    [ "${K6_SOTTO_ASYNC_FSK:-0}" = 0 ] &&
    [ "${K6_SOTTO_MIC:-0}" = 0 ] &&
    [ "${K6_SOTTO_SERVICE:-0}" = 0 ] ||
      { echo "Default native Inbox requires headroom, API26/27, RAM0=stack, font subset and no OTA/Sotto; set K6_NATIVE_INBOX=0 for incompatible experimental profiles" >&2; exit 1; }
    ;;
  *) echo "K6_NATIVE_INBOX must be 0 or 1" >&2; exit 1 ;;
esac

# The serial Inbox injector must be explicitly requested and can never
# enter the standard firmware or a native Inbox build without live serial.
# Notification LED opt-in is available only when the resident Inbox
# supplies read-only unread counts. Never add GPIO/PWM to standard images.
# Autonomous hardware PWM is a distinct experimental image, never mixed
# with the cooperative software PWM. TIM3_CH4 uses PB7 AF10 only.
case "${K6_INBOX_TIM17_PWM:-0}" in
  0) ;;
  1)
    [ "${K6_NATIVE_INBOX:-0}" = 1 ] &&
    [ "${K6_INBOX_LED_BREATHE:-0}" = 0 ] &&
    [ "${K6_INBOX_TIM3_PWM:-0}" = 0 ] ||
      { echo "TIM17 LED PWM needs native Inbox and other LED PWM disabled" >&2; exit 1; }
    ;;
  *) echo "K6_INBOX_TIM17_PWM must be 0 or 1" >&2; exit 1 ;;
esac
case "${K6_INBOX_TIM3_PWM:-0}" in
  0) ;;
  1)
    [ "${K6_NATIVE_INBOX:-0}" = 1 ] &&
    [ "${K6_INBOX_LED_BREATHE:-0}" = 0 ] ||
      { echo "TIM3 LED PWM needs native Inbox and software PWM disabled" >&2; exit 1; }
    ;;
  *) echo "K6_INBOX_TIM3_PWM must be 0 or 1" >&2; exit 1 ;;
esac
case "${K6_INBOX_LED_BREATHE:-0}" in
  0) ;;
  1)
    [ "${K6_NATIVE_INBOX:-0}" = 1 ] ||
      { echo "Inbox LED breathing requires native Inbox" >&2; exit 1; }
    ;;
  *) echo "K6_INBOX_LED_BREATHE must be 0 or 1" >&2; exit 1 ;;
esac
case "${K6_INBOX_SERIAL_TEST:-0}" in
  0) ;;
  1)
    [ "${K6_NATIVE_INBOX:-0}" = 1 ] &&
    [ "${K6_LIVE_SERIAL:-0}" = 1 ] &&
    [ "${K6_REMOTE_UI:-0}" = 1 ] ||
      { echo "Inbox serial diagnostic needs native Inbox, live serial and remote UI" >&2; exit 1; }
    ;;
  *) echo "K6_INBOX_SERIAL_TEST must be 0 or 1" >&2; exit 1 ;;
esac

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
# API31 research overlays are append-only and not all legacy patch scripts
# can be reapplied incrementally to an already generated level-31 host.
# Rebuild from the PINNED upstream source only on explicit request; never
# reset a user's normal source repo or any tree on the default path.
case "${K6_AURA_RESET_GENERATED:-0}" in
  0) ;;
  1)
    [ -z "$(git -C "$WORK" symbolic-ref -q --short HEAD || true)" ] || {
      echo "K6_AURA_RESET_GENERATED refused: generated Aura checkout is on a branch" >&2
      exit 1
    }
    git -C "$WORK" reset --hard "$REV" >/dev/null
    git -C "$WORK" clean -fd >/dev/null
    ;;
  *) echo "K6_AURA_RESET_GENERATED must be 0 or 1" >&2; exit 1 ;;
esac
# Undo late text transforms before applying the source-anchor overlays.
python3 "$HERE/apply-size-trim.py" --restore
python3 "$HERE/apply-ui-out.py" --restore
python3 "$HERE/apply-ascii-ui.py" --restore
python3 "$HERE/apply-compact-text.py" --restore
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
K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-0}" \
  K6_OTA_SERVICE="${K6_OTA_SERVICE:-0}" K6_DESIGNER_SERVICE="${K6_DESIGNER_SERVICE:-0}" K6_SOTTO_SERVICE="${K6_SOTTO_SERVICE:-0}" \
  K6_SSB_TX="${K6_SSB_TX:-0}" \
  K6_MODE_REGISTRY="${K6_MODE_REGISTRY:-0}" K6_PACKET_MAILBOX="${K6_PACKET_MAILBOX:-0}" K6_FSK4800_RX="${K6_FSK4800_RX:-0}" \
  K6_LIVE_SERIAL="${K6_LIVE_SERIAL:-0}" K6_SOTTO_RESOURCES="${K6_SOTTO_RESOURCES:-0}" \
  K6_SOTTO_ASYNC_FSK="${K6_SOTTO_ASYNC_FSK:-0}" K6_SOTTO_MIC="${K6_SOTTO_MIC:-0}" \
  python3 "$HERE/apply-capability-query.py"
python3 "$HERE/apply-ota-service.py"
python3 "$HERE/trim-generated-host.py"
python3 "$HERE/apply-pack-service-gates.py"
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
case "${K6_RASTER_PAGE_RENDER_OPT:-0}" in
  0) ;;
  1) python3 "$HERE/apply-raster-page-render-opt.py" "$WORK" ;;
  *) echo "K6_RASTER_PAGE_RENDER_OPT must be 0 or 1" >&2; exit 1 ;;
esac
case "${K6_RASTER_PACKBITS:-0}" in
  0) ;;
  1)
    [ "${K6_RASTER_PAGE_RENDER_OPT:-0}" = 1 ] || { echo "PackBits requires shared page renderer" >&2; exit 1; }
    python3 "$HERE/apply-raster-packbits.py" "$WORK"
    ;;
  *) echo "K6_RASTER_PACKBITS must be 0 or 1" >&2; exit 1 ;;
esac
python3 "$HERE/apply-serial-lab.py"
python3 "$HERE/apply-compact-edit.py"
python3 "$HERE/apply-compact-format.py"
python3 "$HERE/apply-compact-settings.py"

python3 "$HERE/apply-lean-txdog.py"
python3 "$HERE/apply-el-power.py"
python3 "$HERE/apply-ram0.py"
python3 "$HERE/apply-surf-arena.py"
python3 "$HERE/apply-system-partition.py"
python3 "$HERE/apply-system-demo.py"
python3 "$HERE/apply-system-install.py"
python3 "$HERE/apply-channel-page.py"
python3 "$HERE/apply-settings-page.py"
python3 "$HERE/apply-compact-channel-list.py"
python3 "$HERE/apply-configurable-fsk.py"
python3 "$HERE/apply-fm-budget-gate.py"
python3 "$HERE/apply-native-fm-state-gate.py"
python3 "$HERE/apply-fm-channels-main-sram.py"
if [ "${K6_FONT_SUBSET:-0}" = 1 ]; then python3 "$HERE/apply-font-subset.py"; fi
python3 "$HERE/apply-live-serial.py"
python3 "$HERE/apply-pa-bias-down-guard.py"
python3 "$HERE/apply-ssb-exciter-bench.py"
python3 "$HERE/apply-ssb-exciter-fast-bench.py"
python3 "$HERE/apply-ssb-paon-bench.py"
python3 "$HERE/apply-ssb-fine-vreg-bench.py"
python3 "$HERE/apply-ssb-user-bench.py"
K6_MODE_REGISTRY=${K6_MODE_REGISTRY:-0}
K6_MODE_RFTEST=${K6_MODE_RFTEST:-0}
K6_PACKET_MAILBOX=${K6_PACKET_MAILBOX:-0}
K6_SPI_WORKSPACE=${K6_SPI_WORKSPACE:-0}
K6_FSK4800_RX=${K6_FSK4800_RX:-0}
K6_SOTTO_RESOURCES=${K6_SOTTO_RESOURCES:-0}
K6_SOTTO_ASYNC_FSK=${K6_SOTTO_ASYNC_FSK:-0}
K6_SOTTO_MIC=${K6_SOTTO_MIC:-0}
case "$K6_SOTTO_MIC" in
  0|1) ;;
  *) echo "K6_SOTTO_MIC must be 0 or 1" >&2; exit 1 ;;
esac
if [ "$K6_SOTTO_MIC" = 1 ] && [ "$K6_SOTTO_ASYNC_FSK" != 1 ]; then
  echo "API30 mic requires experimental API29 async FSK service" >&2
  exit 1
fi
case "$K6_SOTTO_ASYNC_FSK" in
  0|1) ;;
  *) echo "K6_SOTTO_ASYNC_FSK must be 0 or 1" >&2; exit 1 ;;
esac
if [ "$K6_SOTTO_ASYNC_FSK" = 1 ] && [ "$K6_SOTTO_RESOURCES" != 1 ]; then
  echo "API29 requires the opt-in API28 resources and API31 host tail" >&2
  exit 1
fi
case "$K6_SOTTO_RESOURCES" in
  0|1) ;;
  *) echo "K6_SOTTO_RESOURCES must be 0 or 1" >&2; exit 1 ;;
esac
if [ "$K6_SOTTO_RESOURCES" = 1 ]; then
  [ "$K6_MODE_REGISTRY" = 1 ] && [ "$K6_PACKET_MAILBOX" = 1 ] || {
    echo "Sotto resources require the API31 host tail and API26/27 (mode registry + packet mailbox)" >&2
    exit 1
  }
fi
case "$K6_FSK4800_RX" in
  0|1) ;;
  *) echo "K6_FSK4800_RX must be 0 or 1" >&2; exit 1 ;;
esac
if [ "$K6_FSK4800_RX" = 1 ]; then
  [ "$K6_MODE_REGISTRY" = 1 ] && [ "$K6_PACKET_MAILBOX" = 1 ] &&
  [ "${K6_FSK_RX_SERVICE:-0}" = 1 ] && [ "${K6_CONFIG_FSK:-0}" = 1 ] &&
  [ "${K6_LEAN_TXDOG:-0}" = 1 ] && [ "$K6_SOTTO_SERVICE" = 0 ] || {
    echo "Experimental FSK4800 RX needs Data, watchdog, API26/27; no resident Sotto" >&2
    exit 1
  }
fi
export K6_MODE_REGISTRY
if [ "$K6_MODE_REGISTRY" = 1 ]; then
  python3 "$HERE/apply-mode-registry.py"
fi
# One optional ephemeral 4 KiB sector, reserved at 0x1FF000.
# Never combine with the legacy full-system-bank page installer.
case "${K6_SPI_WORKSPACE:-0}" in
  0) ;;
  1)
    [ "${K6_MODE_REGISTRY:-0}" = 1 ] &&
    [ "${K6_PACKET_MAILBOX:-0}" = 1 ] &&
    [ "${K6_SYSTEM_INSTALL:-0}" = 0 ] &&
    [ "${K6_RAM0:-0}" = stack ] &&
    [ "${K6_OTA_SERVICE:-0}" = 0 ] &&
    [ "${K6_SOTTO_RESOURCES:-0}" = 0 ] &&
    [ "${K6_FSK4800_RX:-0}" = 0 ] ||
      { echo "K6_SPI_WORKSPACE requires cable-only API27 and RAM0=stack, no system installer/Sotto/RX4800" >&2; exit 1; }
    ;;
  *) echo "K6_SPI_WORKSPACE must be 0 or 1" >&2; exit 1 ;;
esac
export K6_SPI_WORKSPACE
if [ "$K6_PACKET_MAILBOX" = 1 ]; then
  [ "$K6_MODE_REGISTRY" = 1 ] || { echo "Packet mailbox requires K6_MODE_REGISTRY=1" >&2; exit 1; }
  python3 "$HERE/apply-packet-mailbox.py"
  python3 "$HERE/apply-packet-dispatch.py"
fi
# API31 defines the stable API28-31 host tail; the optional RX4800 receiver
# itself remains separately gated by K6_FSK4800_RX.
if [ "$K6_FSK4800_RX" = 1 ] || [ "$K6_SOTTO_RESOURCES" = 1 ]; then
  python3 "$HERE/apply-sotto-rx4800.py"
fi
if [ "$K6_SOTTO_RESOURCES" = 1 ]; then
  python3 "$HERE/apply-sotto-api28-resources.py"
fi
# Experimental codec resource path only: stream one SPI NOR READ transaction
# with a final bounded BSY check instead of waiting for BUSY after every byte.
# Never change default NOR reads or the module-loader flash path.
case "${K6_SOTTO_FAST_SPI:-0}" in
  0) K6_SOTTO_FAST_SPI=0 python3 "$HERE/apply-sotto-fast-spi.py" ;;
  1)
    [ "$K6_SOTTO_RESOURCES" = 1 ] || {
      echo "K6_SOTTO_FAST_SPI requires the Sotto resource service" >&2; exit 1;
    }
    python3 "$HERE/apply-sotto-fast-spi.py"
    ;;
  *) echo "K6_SOTTO_FAST_SPI must be 0 or 1" >&2; exit 1 ;;
esac
# Opt-in cable-only SPI timing report; requires *both* Sotto resources and
# streaming read support. Never enters TX; no radio writes in this overlay.
case "${K6_SOTTO_SPI_BENCH:-0}" in
  0) K6_SOTTO_SPI_BENCH=0 python3 "$HERE/apply-sotto-spi-bench.py" ;;
  1)
    [ "${K6_SOTTO_FAST_SPI:-0}" = 1 ] || {
      echo "K6_SOTTO_SPI_BENCH requires K6_SOTTO_FAST_SPI=1" >&2; exit 1;
    }
    K6_SOTTO_SPI_BENCH=1 python3 "$HERE/apply-sotto-spi-bench.py" ;;
  *) echo "K6_SOTTO_SPI_BENCH must be 0 or 1" >&2; exit 1 ;;
esac
if [ "$K6_SOTTO_ASYNC_FSK" = 1 ]; then
  python3 "$HERE/apply-sotto-api29-async-fsk.py"
fi
if [ "$K6_SOTTO_MIC" = 1 ]; then
  python3 "$HERE/apply-sotto-api30-mic.py"
  python3 "$HERE/apply-mic-result-serial.py"
fi
# Opt-in, intentionally restricted voice-lab-only RAM0 experiment: the
# ordinary BlowFang host does not expose Spectrum or Satellite. Preserve
# every API27 mailbox entry and the watchdog; never enable on the user image.
case "${K6_SOTTO_VOICE_RAM_LAB:-0}" in
  0) ;;
  1)
    [ "$K6_RAM0" = 1 ] && [ "$K6_SOTTO_MIC" = 1 ] &&
    [ "$K6_SOTTO_RESOURCES" = 1 ] && [ "$K6_PACKET_MAILBOX" = 1 ] &&
    [ "${K6_NATIVE_INBOX:-0}" = 0 ] &&
    case ",$FEATURES," in *,blowfang-host,*) true;; *) false;; esac ||
      { echo "Voice RAM lab requires BlowFang-host, RAM0=1, MIC/Packet API and no native Inbox" >&2; exit 1; }
    python3 "$HERE/apply-sotto-voice-ram-lab.py"
    ;;
  *) echo "K6_SOTTO_VOICE_RAM_LAB must be 0 or 1" >&2; exit 1;;
esac
# Opt-in Catalog-only Sotto host: no SSTV/Satellite/Settings/Channels UI.
# Save protected RAM0 for the full name cache; original radio firmware is
# explicitly unaffected. Requires the ABI-preserving voice RAM layout.
case "${K6_SOTTO_VOICE_CATALOG_LAB:-0}" in
  0) ;;
  1)
    [ "${K6_SOTTO_VOICE_RAM_LAB:-0}" = 1 ] &&
    [ "${K6_NATIVE_INBOX:-0}" = 0 ] &&
    case ",$FEATURES," in *,blowfang-host,*) true;; *) false;; esac ||
      { echo "Catalog-only voice lab requires prior RAM lab, Blowfang host and no native Inbox" >&2; exit 1; }
    python3 "$HERE/apply-sotto-voice-catalog-lab.py"
    ;;
  *) echo "K6_SOTTO_VOICE_CATALOG_LAB must be 0 or 1" >&2; exit 1;;
esac
python3 "$HERE/apply-module-resources.py"
if [ "${K6_SPI_WORKSPACE:-0}" = 1 ]; then
  python3 "$HERE/apply-spi-workspace.py"
fi
# Alternate diagnostic host for codebook encoder on synthetic 8-kHz PCM.
# This mode is NOT a replacement for the GP0 live-microphone firmware.
if [ "${K6_SOTTO_SYNTH_HOST:-0}" = 1 ]; then
  [ "$K6_SOTTO_MIC" = 0 ] && [ "${K6_RAM0:-0}" = 1 ] &&
  [ "${K6_LIVE_SERIAL:-0}" = 1 ] || {
    echo "Synthetic host requires MIC=0, RAM0=1, LIVE_SERIAL=1" >&2; exit 1;
  }
  python3 "$HERE/apply-sotto-synth-host-ram0.py"
fi
# Optional foreground-only fault counters, readable through 0x75 after GP0
# returns. The original module binary and default firmware stay unchanged.
case "${K6_SOTTO_GP0_TRACE:-0}" in
  0) K6_SOTTO_GP0_TRACE=0 python3 "$HERE/apply-sotto-gp0-fault.py" ;;
  1)
    [ "$K6_SOTTO_RESOURCES" = 1 ] && [ "$K6_SOTTO_ASYNC_FSK" = 1 ] && [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] || {
      echo "K6_SOTTO_GP0_TRACE requires resources, FSK async, GP0 mic, and expanded RAM0=1" >&2; exit 1;
    }
    K6_SOTTO_GP0_TRACE=1 python3 "$HERE/apply-sotto-gp0-fault.py" ;;
  *) echo "K6_SOTTO_GP0_TRACE must be 0 or 1" >&2; exit 1 ;;
esac
if [ "$K6_MODE_RFTEST" = 1 ]; then
  [ "$K6_MODE_REGISTRY" = 1 ] || { echo "RFTEST discovery requires K6_MODE_REGISTRY=1" >&2; exit 1; }
fi
if [ "${K6_REMOTE_UI:-0}" = 1 ]; then
  [ "${K6_LIVE_SERIAL:-0}" = 1 ] || { echo "Remote UI requires live serial" >&2; exit 1; }
  case ",$FEATURES," in
    *,blowfang-host,*) ;;
    *) echo "Remote UI requires the Flux host LCD framebuffer" >&2; exit 1 ;;
  esac
  python3 "$HERE/apply-remote-ui.py"
  python3 "$HERE/apply-module-live.py"
fi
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
  K6_MODE_REGISTRY="$K6_MODE_REGISTRY" K6_PACKET_MAILBOX="$K6_PACKET_MAILBOX" K6_FSK4800_RX="$K6_FSK4800_RX" \
  K6_SOTTO_RESOURCES="$K6_SOTTO_RESOURCES" K6_SOTTO_ASYNC_FSK="$K6_SOTTO_ASYNC_FSK" K6_SOTTO_MIC="$K6_SOTTO_MIC" \
  K6_OUT="$OUT/c-build" sh "$ROOT/tools/k6_build.sh"
mkdir -p "$WORK/lib"
cp "$OUT/c-build/libsotto_k6.a" "$WORK/lib/libsotto_k6.a"
if [ "${K6_NATIVE_INBOX:-0}" = 1 ]; then
  python3 "$HERE/apply-native-inbox-build.py" "$WORK"
  if [ "${K6_MEM_CATEGORIES:-1}" = 1 ]; then
    python3 "$HERE/apply-memory-categories.py" "$WORK"
  fi
fi
if [ "${K6_INBOX_SERIAL_TEST:-0}" = 1 ]; then
  python3 "$HERE/apply-inbox-serial-test.py" "$WORK"
fi
if [ "${K6_INBOX_LED_BREATHE:-0}" = 1 ]; then
  python3 "$HERE/apply-inbox-led-breathe.py" "$WORK"
fi
if [ "${K6_INBOX_TIM3_PWM:-0}" = 1 ]; then
  python3 "$HERE/apply-inbox-led-hwpwm.py" "$WORK"
fi
if [ "${K6_INBOX_TIM17_PWM:-0}" = 1 ]; then
  python3 "$HERE/apply-inbox-led-tim17.py" "$WORK"
fi
PACK_CFG=""
if [ "$K6_MODE_REGISTRY" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_mode_registry"; fi
if [ "$K6_PACKET_MAILBOX" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_packet_mailbox"; fi
if [ "${K6_SOTTO_VOICE_RAM_LAB:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_sotto_voice_ram_lab"; fi
if [ "${K6_SOTTO_VOICE_CATALOG_LAB:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_sotto_voice_catalog_lab"; fi
if [ "${K6_SPI_WORKSPACE:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_spi_workspace"; fi
if [ "${K6_NATIVE_INBOX:-0}" = 1 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_shared_resident --cfg k6_shared_vfo_badge --cfg k6_native_inbox"
fi
if [ "${K6_INBOX_SERIAL_TEST:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_inbox_serial_test"; fi
if [ "${K6_INBOX_LED_BREATHE:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_inbox_led_breathe"; fi
if [ "${K6_INBOX_TIM3_PWM:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_inbox_tim3_pwm"; fi
if [ "${K6_INBOX_TIM17_PWM:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_inbox_tim17_pwm"; fi
if [ "$K6_FSK4800_RX" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_fsk4800_rx"; fi
if [ "$K6_SOTTO_RESOURCES" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_sotto_resources"; fi
# Sotto's codebook and deck in the image instead of SPI flash (35 KB; the voice lab image has room).
case "${K6_SOTTO_EMBED:-0}" in
  0) ;;
  1) [ "$K6_SOTTO_RESOURCES" = 1 ] || { echo "K6_SOTTO_EMBED requires the Sotto resource service" >&2; exit 1; }
     PACK_CFG="$PACK_CFG --cfg k6_sotto_embed" ;;
  *) echo "K6_SOTTO_EMBED must be 0 or 1" >&2; exit 1 ;;
esac
if [ "$K6_SOTTO_ASYNC_FSK" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_sotto_async_fsk"; fi
# Experimental bounded FSK preload. Default keeps the bench-qualified
# single-call path. GP0 or explicitly gated synthetic-RF hosts may stage writes.
case "${K6_SOTTO_FSK_COOP_PRELOAD:-0}" in
  0) ;;
  1)
    [ "$K6_SOTTO_ASYNC_FSK" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] && {
      [ "$K6_SOTTO_MIC" = 1 ] || {
        [ "$K6_SOTTO_MIC" = 0 ] && [ "${K6_SOTTO_SYNTH_HOST:-0}" = 1 ] &&
        [ "${K6_LIVE_SERIAL:-0}" = 1 ] && [ "${K6_LEAN_TXDOG:-0}" = 1 ];
      }
    } || {
      echo "Cooperative FSK requires MIC or gated live synthetic-TX host (API29, RAM0, TXDOG)" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_fsk_coop_preload" ;;
  *) echo "K6_SOTTO_FSK_COOP_PRELOAD must be 0 or 1" >&2; exit 1 ;;
esac
if [ "$K6_SOTTO_MIC" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_sotto_mic"; fi
if [ "${K6_SOTTO_SPI_BENCH:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_sotto_spi_bench"; fi
if [ "${K6_SOTTO_GP0_TRACE:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_trace"; fi
# Optional GPF1 supplement: precise DMA failure discriminator, bounded
# resource-read timing and FSK preload timing; 16 extra protected RAM0 bytes.
case "${K6_SOTTO_GP0_TIMING:-0}" in
  0) ;;
  1)
    [ "${K6_SOTTO_GP0_TRACE:-0}" = 1 ] && [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] || {
      echo "K6_SOTTO_GP0_TIMING requires GPF1 trace, mic capture, and expanded RAM0=1" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_timing" ;;
  *) echo "K6_SOTTO_GP0_TIMING must be 0 or 1" >&2; exit 1 ;;
esac
# Optional exact 87,260 Hz GP0 decimator divider; all non-GP0 builds and
# other mic sample rates retain the original restoring-divider path.
case "${K6_SOTTO_GP0_FAST_ISR:-0}" in
  0) ;;
  1)
    [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] || {
      echo "K6_SOTTO_GP0_FAST_ISR requires GP0 mic and expanded RAM0=1" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_fast_isr" ;;
  *) echo "K6_SOTTO_GP0_FAST_ISR must be 0 or 1" >&2; exit 1 ;;
esac
# Experimental pre-decimation anti-aliasing for GP0 PDM. Three 32-bit Q7
# states plus only shifts and adds in the IRQ. Default remains unchanged.
case "${K6_SOTTO_GP0_AA3:-0}" in
  0) ;;
  1)
    [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_FAST_ISR:-0}" = 1 ] || {
      echo "K6_SOTTO_GP0_AA3 requires GP0 mic, RAM0=1 and fast ISR" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_aa3" ;;
  *) echo "K6_SOTTO_GP0_AA3 must be 0 or 1" >&2; exit 1 ;;
esac
# Offline-only alternative: eleven-tap boxcar pre-decimation filter. Do
# not combine with AA3, and do not flash before real ISR/voice qualification.
case "${K6_SOTTO_GP0_FIR11:-0}" in
  0) ;;
  1)
    [ "${K6_SOTTO_MIC}" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_FAST_ISR:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_AA3:-0}" = 0 ] && [ "${K6_SOTTO_GP0_FIR11_LATE:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_CIC3:-0}" = 0 ] || {
      echo "K6_SOTTO_GP0_FIR11 requires GP0 mic, RAM0, fast ISR, and AA3=0" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_fir11" ;;
  *) echo "K6_SOTTO_GP0_FIR11 must be 0 or 1" >&2; exit 1 ;;
esac
# Offline-only lower-cost FIR11 option: defer /11 to the 8kHz sample
# rather than dividing every 87.26kHz raw group. No radio qualification.
case "${K6_SOTTO_GP0_FIR11_LATE:-0}" in
  0) ;;
  1)
    [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_FAST_ISR:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_FIR11:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_AA3:-0}" = 0 ] || {
      echo "K6_SOTTO_GP0_FIR11_LATE requires GP0 mic, RAM0, fast ISR, FIR11=0, AA3=0" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_fir11_late" ;;
  *) echo "K6_SOTTO_GP0_FIR11_LATE must be 0 or 1" >&2; exit 1 ;;
esac
# Experimental CIC2/R=8 PDM anti-aliasing: two 16-bit wrapping
# integrators per input group, comb+fractional-PCM work only every 8 groups.
# Offline only; must not combine with other input prefilters.
case "${K6_SOTTO_GP0_CIC2:-0}" in
  0) ;;
  1)
    [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_FAST_ISR:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_AA3:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11_LATE:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_CIC3:-0}" = 0 ] || {
      echo "K6_SOTTO_GP0_CIC2 requires GP0 mic, RAM0, fast ISR, AA3=FIR11=FIR11_LATE=0" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_cic2" ;;
  *) echo "K6_SOTTO_GP0_CIC2 must be 0 or 1" >&2; exit 1 ;;
esac
# Experimental CIC3/R=8. Three wrapped integrators and combs, all bounded
# to 16-bit state; 8k fractional output math runs once per 8 groups.
case "${K6_SOTTO_GP0_CIC3:-0}" in
  0) ;;
  1)
    [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_FAST_ISR:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_AA3:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11_LATE:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_CIC2:-0}" = 0 ] || {
      echo "K6_SOTTO_GP0_CIC3 requires GP0 mic, RAM0, fast ISR and all other prefilters OFF" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_cic3" ;;
  *) echo "K6_SOTTO_GP0_CIC3 must be 0 or 1" >&2; exit 1 ;;
esac
# Experimental 4096x8bit raw-group RF diagnostic capture. Entirely absent
# unless explicitly requested, requires existing bounded mic/fast IRQ path.
# It is NOT a normal module API and never enables PTT on its own.
case "${K6_SOTTO_GP0_POPCOUNT_AIR:-0}" in
  0) ;;
  1)
    [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_FAST_ISR:-0}" = 1 ] &&
    [ "${K6_SOTTO_ASYNC_FSK:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_AA3:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11_LATE:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_CIC2:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_CIC3:-0}" = 0 ] || {
      echo "K6_SOTTO_GP0_POPCOUNT_AIR requires MIC, RAM0, FAST_ISR, FSK and all prefilters OFF" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_popcount_air" ;;
  *) echo "K6_SOTTO_GP0_POPCOUNT_AIR must be 0 or 1" >&2; exit 1 ;;
esac
# Experimental GP0 PCM sample-clock calibration, based on real 500Hz and
# 1kHz pre-vocoder RF dumps (~8530 produced PCM/s on this one radio).
# This is an offline-only candidate: opt-in, not universal hardware timing.
# It changes only the fractional output count weight (8000 -> 7500), NOT the
# 87260 denominator or its exact fast integer divider. Keep prefilters off
# during qualification so ISR utilization/noise effects are not confounded.
case "${K6_SOTTO_GP0_CLOCK_7500:-0}" in
  0) ;;
  1)
    [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_FAST_ISR:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_AA3:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11_LATE:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_CIC2:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_CIC3:-0}" = 0 ] || {
      echo "K6_SOTTO_GP0_CLOCK_7500 requires GP0 mic, RAM0=1, fast ISR and all GP0 prefilters OFF" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_clock_7500" ;;
  *) echo "K6_SOTTO_GP0_CLOCK_7500 must be 0 or 1" >&2; exit 1 ;;
esac
# Experimental receive-less GP0 microphone PGA A/B probe. Runtime API30 op7
# parameter n=0 leaves the old state byte-identical; n=8..12 selects a
# bounded gain code for REG18[15:11], with exact restore on GP0 exit.
# Do NOT flash without an isolated memory/ISR and physical-path safety gate.
case "${K6_SOTTO_GP0_PGA_SWEEP:-0}" in
  0) ;;
  1)
    [ "$K6_SOTTO_MIC" = 1 ] && [ "${K6_RAM0:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_FAST_ISR:-0}" = 1 ] &&
    [ "${K6_SOTTO_GP0_AA3:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_FIR11_LATE:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_CIC2:-0}" = 0 ] &&
    [ "${K6_SOTTO_GP0_CIC3:-0}" = 0 ] || {
      echo "K6_SOTTO_GP0_PGA_SWEEP requires mic + RAM0 + fast ISR and no input prefilters" >&2
      exit 1
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_pga_sweep" ;;
  *) echo "K6_SOTTO_GP0_PGA_SWEEP must be 0 or 1" >&2; exit 1 ;;
esac
# Hardware-counted GP0 mic reader (comparator + gated TIM3) in place of the DMA popcount one.
case "${K6_SOTTO_GP0_GATE:-0}" in
  0) ;;
  1)
    [ "${K6_SOTTO_GP0_PGA_SWEEP:-0}" = 1 ] && [ "${K6_SOTTO_GP0_TRACE:-0}" = 0 ] || {
      echo "K6_SOTTO_GP0_GATE requires the PGA host and no GP0 fault trace" >&2; exit 1;
    }
    PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_gate" ;;
  *) echo "K6_SOTTO_GP0_GATE must be 0 or 1" >&2; exit 1 ;;
esac
# Bench-only compact PGA layout: move UART RX ring out of RAM0 and use
# a 12,800B arena (the existing SURF-size contract). This restores a
# >4KiB main stack while retaining enough room for the 2KiB raw GP0
# measurement module. No code path changes in default firmware builds.
case "${K6_GP0_PGA_COMPACT_ARENA:-0}" in
  0) ;;
  1)
    [ "${K6_SOTTO_GP0_PGA_SWEEP:-0}" = 1 ] &&
    [ "${K6_RAM0:-0}" = 1 ] &&
    [ "${K6_SOTTO_MIC:-0}" = 1 ] ||
      { echo "Compact GP0 PGA arena requires experimental PGA host, RAM0=1 and MIC" >&2; exit 1; }
    python3 "$HERE/apply-gp0-pga-compact-arena.py"
    PACK_CFG="$PACK_CFG --cfg k6_gp0_pga_compact_arena"
    ;;
  *) echo "K6_GP0_PGA_COMPACT_ARENA must be 0 or 1" >&2; exit 1 ;;
esac
# Only full expanded RAM0 builds borrow spare protected SRAM0 for API28-31
# persistent registers/context. Standard and RAM0=stack images are unchanged.
if [ "${K6_RAM0:-0}" = 1 ] && {
  [ "$K6_SOTTO_MIC" = 1 ] || [ "${K6_SOTTO_SYNTH_HOST:-0}" = 1 ];
}; then
  PACK_CFG="$PACK_CFG --cfg k6_sotto_ram0_state"
fi
if [ "$K6_MODE_RFTEST" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_mode_rftest"; fi
if [ "${K6_LIVE_SERIAL:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_live_serial"; fi
if [ "${K6_REMOTE_UI:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_remote_ui"; fi
if [ "$K6_PA_BIAS_BENCH" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_pa_bias_bench"; fi
# API28 Sotto resources resolve logical module-library slots through the
# same read-only location helper as User Store. Install that helper whenever
# resources are enabled, without enabling the optional write-capable store.
if [ "${K6_USER_STORE:-0}" = 1 ] || [ "$K6_SOTTO_RESOURCES" = 1 ]; then
  python3 "$HERE/apply-user-store.py"
fi
if [ "${K6_USER_STORE:-0}" = 1 ]; then
  python3 "$HERE/apply-user-restore.py"
  PACK_CFG="$PACK_CFG --cfg k6_user_store"
fi
if [ "${K6_MEMORY_BANK:-0}" = 1 ]; then
  python3 "$HERE/apply-memory-bank.py"
  PACK_CFG="$PACK_CFG --cfg k6_memory_bank"
fi
if [ "${K6_CHANNEL_PAGE:-0}" = 1 ]; then
  { [ "${K6_RAM0:-0}" = 1 ] || [ "${K6_RAM0:-0}" = stack ]; } && [ "${K6_SYSTEM_INSTALL:-0}" = 1 ] && [ "${K6_SYSTEM_DEMO:-0}" = 0 ] && [ "${K6_VFO_PROBE:-0}" = 0 ] && [ "$K6_SOTTO_SERVICE" = 0 ] || { echo "Channel page requires expanded cable-only arena and installer (no resident probe/demo)" >&2; exit 1; }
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
# The Scan pack's SURF needs >1.8 KiB scratch after its code and host LCD
# stack. Borrow exactly 1 KiB from the protected main-stack reservation.
case "${K6_SURF_ARENA:-0}" in
  0) ;;
  1)
    [ "${K6_RAM0:-0}" = stack ] && [ "${K6_SCAN_SERVICE:-0}" = 1 ] ||
      { echo "K6_SURF_ARENA requires Scan and K6_RAM0=stack" >&2; exit 1; }
    PACK_CFG="$PACK_CFG --cfg k6_surf_arena"
    ;;
  *) echo "K6_SURF_ARENA must be 0 or 1" >&2; exit 1 ;;
esac
if [ "${K6_CONFIG_FSK:-0}" = 1 ]; then
  [ "${K6_FSK_RX_SERVICE:-0}" = 1 ] && [ "${K6_LEAN_TXDOG:-0}" = 1 ] || { echo "Config FSK requires Data and watchdog" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_config_fsk"
fi
K6_ORANGE_FSK=${K6_ORANGE_FSK:-0}
K6_ORANGE_FSK_TX=${K6_ORANGE_FSK_TX:-0}
case "$K6_ORANGE_FSK" in 0|1) ;; *) echo "K6_ORANGE_FSK must be 0 or 1" >&2; exit 1 ;; esac
case "$K6_ORANGE_FSK_TX" in 0|1) ;; *) echo "K6_ORANGE_FSK_TX must be 0 or 1" >&2; exit 1 ;; esac
if [ "$K6_ORANGE_FSK_TX" = 1 ] && [ "$K6_ORANGE_FSK" != 1 ]; then
  echo "K6_ORANGE_FSK_TX requires K6_ORANGE_FSK=1" >&2
  exit 1
fi
if [ "$K6_ORANGE_FSK" = 1 ]; then
  [ "${K6_FSK_RX_SERVICE:-0}" = 1 ] || { echo "K6_ORANGE_FSK requires K6_FSK_RX_SERVICE=1" >&2; exit 1; }
  case ",$FEATURES," in
    *,fd6818b,*) echo "K6_ORANGE_FSK is for original FD6818 (0x4819), not fd6818b" >&2; exit 1 ;;
  esac
  PACK_CFG="$PACK_CFG --cfg k6_orange_fsk"
  if [ "$K6_ORANGE_FSK_TX" = 1 ]; then
    PACK_CFG="$PACK_CFG --cfg k6_orange_fsk_tx"
  fi
  python3 "$HERE/apply-orange-fsk.py" "$WORK"
fi
if [ "${K6_EL_POWER:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_el_power"; fi
if [ "${K6_LEAN_TXDOG:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_lean_txdog"; fi
if [ "${K6_HEALTH_TELEMETRY:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_health_telemetry"; fi
if [ "${K6_NATIVE_FM:-1}" = 0 ]; then PACK_CFG="$PACK_CFG --cfg k6_no_native_fm"; fi
if [ "${K6_FONT_SUBSET:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_font_subset"; fi
if [ "${K6_RASTER_BOOT:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_raster_boot"; fi
if [ "${K6_SERIAL_TRANSPORT:-0}" = 1 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_serial_transport"
fi
if [ "${K6_SETTINGS_PAGE:-0}" = 1 ]; then
  [ "${K6_CHANNEL_PAGE:-0}" = 1 ] || { echo "Settings page requires channel page loader" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_settings_page"
fi
if [ "${K6_IQ_PAGE:-0}" = 1 ]; then
  [ "${K6_SERIAL_IQ:-0}" = 1 ] && { [ "${K6_RAM0:-0}" = 1 ] || [ "${K6_RAM0:-0}" = stack ]; } && [ "${K6_SYSTEM_INSTALL:-0}" = 1 ] || { echo "IQ page requires expanded arena and system installer" >&2; exit 1; }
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
if [ "${K6_SOTTO_VFO:-0}" = 1 ]; then
  [ "${K6_VFO_SELECTOR:-0}" = 1 ] || { echo "SOTTO VFO mode requires the VFO selector (K6_VFO_SELECTOR=1)" >&2; exit 1; }
  python3 "$HERE/apply-sotto-installed-vfo-mode.py"
  PACK_CFG="$PACK_CFG --cfg k6_sotto_vfo"
fi
if [ "${K6_SOTTO_RFTEST:-0}" = 1 ]; then
  [ "${K6_SOTTO_VFO:-0}" = 1 ] || { echo "SOTTO RFTEST requires SOTTO VFO mode (K6_SOTTO_VFO=1)" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_sotto_rftest"
fi
if [ "${K6_SCHEDULED_PROBE:-0}" = 1 ]; then
  [ "${K6_VFO_SELECTOR:-0}" = 1 ] || { echo "Scheduled probe requires selector" >&2; exit 1; }
  PACK_CFG="$PACK_CFG --cfg k6_scheduled_probe"
fi
if [ "$K6_OTA_SERVICE" = 0 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_no_ota"
fi
if [ "${K6_DESIGNER_SERVICE:-0}" = 1 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_designer --cfg k6_shared_crc32"
fi
if [ "${K6_FSK_RX_SERVICE:-0}" = 0 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_no_fsk_rx"
fi
if [ "${K6_SCAN_SERVICE:-1}" = 0 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_no_scan"
fi
if [ "$K6_SOTTO_SERVICE" = 0 ]; then
  PACK_CFG="$PACK_CFG --cfg k6_no_sotto"
fi
# Optional, measured code-size tuning for the Designer + API27 inbox image.
# Do not make this the default: LLVM inline heuristics and ISR timing need
# requalification for each pinned compiler/firmware configuration.
case "${K6_INBOX_HEADROOM:-0}" in
  0) INBOX_RUSTFLAGS="" ;;
  1)
    [ "${K6_NATIVE_INBOX:-0}" = 1 ] && [ "${K6_PACKET_MAILBOX:-0}" = 1 ] ||
      { echo "Inbox headroom tuning requires native Inbox and API27 mailbox" >&2; exit 1; }
    INBOX_RUSTFLAGS=" -C llvm-args=-inline-threshold=12"
    ;;
  *) echo "K6_INBOX_HEADROOM must be 0 or 1" >&2; exit 1 ;;
esac
# Flash size trim (docs/k6-flash-trim-20261220.md): source edits that keep
# behavior, plus two code-generation limits. Small match statements become
# compare chains instead of jump tables, and shorter common tails are merged.
case "${K6_SIZE_TRIM:-0}" in
  0) ;;
  1)
    [ "${K6_NATIVE_INBOX:-0}" = 1 ] && [ "${K6_PACKET_MAILBOX:-0}" = 1 ] ||
      { echo "Flash size trim is qualified for the native Inbox profile only" >&2; exit 1; }
    INBOX_RUSTFLAGS="$INBOX_RUSTFLAGS -C llvm-args=-min-jump-table-entries=8 -C llvm-args=-tail-merge-size=2"
    ;;
  *) echo "K6_SIZE_TRIM must be 0 or 1" >&2; exit 1 ;;
esac
# C LLVM LTO is opt-in. Do not enable rustc linker-plugin-lto: it
# broke ARM compiler builtins and the module-loader assembly entry.
case "${K6_C_LTO:-0}" in
  0|1|2) ;;
  *) echo "K6_C_LTO must be 0, 1, or 2" >&2; exit 1 ;;
esac
python3 "$HERE/apply-inbox-headroom.py" "$WORK/src/app/keys.rs" "${K6_INBOX_HEADROOM:-0}"
# Amateur-service builds do not expose analog voice inversion, and the
# upstream settings byte remains reserved to preserve existing SPI layouts.
python3 "$HERE/apply-no-voice-scrambler.py" "$WORK"
# Remove legacy MDC1200 roger burst (retain regular beep and DTMF/FSK).
python3 "$HERE/apply-no-mdc-roger.py" "$WORK"
# Retire automatic analog DTMF ANI and contact-selective calling.
python3 "$HERE/apply-no-auto-ani.py" "$WORK"
if [ "${K6_NATIVE_INBOX:-0}" = 1 ] && [ "${K6_PACKET_MAILBOX:-0}" = 1 ]; then
  python3 "$HERE/apply-notification-routing.py" "$WORK"
fi
case "${K6_NATIVE_MODE_IDENTITY:-0}" in
  0) if grep -q 'Unavailable(u8)' "$WORK/src/drivers/fd6818b.rs"; then
       echo "Native mode identity overlay requires a pinned generated reset to disable" >&2; exit 1
     fi ;;
  1) python3 "$HERE/apply-native-mode-identity.py" ;;
  *) echo "K6_NATIVE_MODE_IDENTITY must be 0 or 1" >&2; exit 1 ;;
esac
case "${K6_ANALOG_RX:-0}" in
  0) ;;
  1) [ "${K6_LOGICAL_RESIDENT:-0}" = 1 ] && [ "${K6_NATIVE_MODE_IDENTITY:-0}" = 1 ] ||
       { echo "Analog RX requires logical resident and preserved mode identity" >&2; exit 1; }
     PACK_CFG="$PACK_CFG --cfg k6_analog_rx" ;;
  *) echo "K6_ANALOG_RX must be 0 or 1" >&2; exit 1 ;;
esac
case "${K6_ANALOG_CW_TX:-0}" in
  0) ;;
  1) [ "${K6_ANALOG_RX:-0}" = 1 ] ||
       { echo "Provider-gated CW TX requires analog RX runtime" >&2; exit 1; }
     PACK_CFG="$PACK_CFG --cfg k6_analog_cw_tx" ;;
  *) echo "K6_ANALOG_CW_TX must be 0 or 1" >&2; exit 1 ;;
esac
case "${K6_LOGICAL_RESIDENT:-0}" in
  0) ;;
  1)
    [ "${K6_NATIVE_MODE_IDENTITY:-0}" = 1 ] && [ "${K6_VFO_SPI_PROBE:-0}" = 1 ] &&
    [ "${K6_VFO_SELECTOR:-0}" = 0 ] && [ "$K6_SOTTO_SERVICE" = 0 ] &&
    [ "${K6_SERIAL_IQ:-0}" = 0 ] && [ "${K6_SYSTEM_INSTALL:-0}" = 0 ] &&
    [ "${K6_SCHEDULED_PROBE:-0}" = 0 ] ||
      { echo "Logical resident requires native identity, SPI probe, no legacy selector/Sotto/IQ/system installer" >&2; exit 1; }
    python3 "$HERE/apply-logical-resident.py"
    PACK_CFG="$PACK_CFG --cfg k6_logical_resident"
    ;;
  *) echo "K6_LOGICAL_RESIDENT must be 0 or 1" >&2; exit 1 ;;
esac
if [ -n "$PACK_CFG" ]; then
  python3 "$HERE/apply-ascii-ui.py"
  python3 "$HERE/apply-compact-text.py"
  case "${K6_TEXT_DRAW_ITER_OPT:-0}" in
    0) ;;
    1) python3 "$HERE/apply-compact-text-draw-opt.py" "$WORK" ;;
    *) echo "K6_TEXT_DRAW_ITER_OPT must be 0 or 1" >&2; exit 1 ;;
  esac
  case "${K6_GLYPH_PAGE_SHARE_OPT:-0}" in
    0) ;;
    1) python3 "$HERE/apply-glyph-page-share-opt.py" "$WORK" ;;
    *) echo "K6_GLYPH_PAGE_SHARE_OPT must be 0 or 1" >&2; exit 1 ;;
  esac
  if [ "${K6_FONT_SUBSET:-0}" = 1 ]; then python3 "$HERE/apply-ui-out.py"; fi
  python3 "$HERE/apply-flash-dedup.py"
  if [ "${K6_SIZE_TRIM:-0}" = 1 ]; then python3 "$HERE/apply-size-trim.py"; fi
  python3 "$HERE/apply-ssb-tx.py" "$WORK"
  python3 "$HERE/apply-ssb-rx.py" "$WORK"
  python3 "$HERE/apply-xtal-trim.py" "$WORK"
  python3 "$HERE/apply-sotto-mode.py" "$WORK"
  if [ "${K6_SSB_TX:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_ssb_tx"; fi
  if [ "${K6_SOTTO_MODE:-0}" = 1 ]; then PACK_CFG="$PACK_CFG --cfg k6_sotto_mode"; fi
  (cd "$WORK" && K6_AURA_FEATURES="$FEATURES" K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-0}" RUSTFLAGS="${RUSTFLAGS:-} -C link-arg=-Tlink.x$PACK_CFG$INBOX_RUSTFLAGS" "$K6_CARGO" build --release --features "$FEATURES")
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
  case "${K6_RASTER_PAGE_RENDER_OPT:-0}" in
    0) ;;
    1) python3 "$HERE/apply-raster-page-render-opt.py" "$WORK" ;;
    *) echo "K6_RASTER_PAGE_RENDER_OPT must be 0 or 1" >&2; exit 1 ;;
  esac
  case "${K6_RASTER_PACKBITS:-0}" in
    0) ;;
    1)
      [ "${K6_RASTER_PAGE_RENDER_OPT:-0}" = 1 ] || { echo "PackBits requires shared page renderer" >&2; exit 1; }
      python3 "$HERE/apply-raster-packbits.py" "$WORK"
      ;;
    *) echo "K6_RASTER_PACKBITS must be 0 or 1" >&2; exit 1 ;;
  esac
  if [ -n "$PACK_CFG" ]; then
    python3 "$HERE/apply-ascii-ui.py"
    python3 "$HERE/apply-compact-text.py"
    case "${K6_TEXT_DRAW_ITER_OPT:-0}" in
        0) ;;
        1) python3 "$HERE/apply-compact-text-draw-opt.py" "$WORK" ;;
        *) echo "K6_TEXT_DRAW_ITER_OPT must be 0 or 1" >&2; exit 1 ;;
      esac
    case "${K6_GLYPH_PAGE_SHARE_OPT:-0}" in
      0) ;;
      1) python3 "$HERE/apply-glyph-page-share-opt.py" "$WORK" ;;
      *) echo "K6_GLYPH_PAGE_SHARE_OPT must be 0 or 1" >&2; exit 1 ;;
    esac
    if [ "${K6_FONT_SUBSET:-0}" = 1 ]; then python3 "$HERE/apply-ui-out.py"; fi
    python3 "$HERE/apply-flash-dedup.py"
    if [ "${K6_SIZE_TRIM:-0}" = 1 ]; then python3 "$HERE/apply-size-trim.py"; fi
    python3 "$HERE/apply-ssb-tx.py" "$WORK"
    python3 "$HERE/apply-ssb-rx.py" "$WORK"
    python3 "$HERE/apply-xtal-trim.py" "$WORK"
    python3 "$HERE/apply-sotto-mode.py" "$WORK"
    (cd "$WORK" && K6_AURA_FEATURES="$FEATURES" K6_SCAN_SERVICE="${K6_SCAN_SERVICE:-1}" K6_FSK_RX_SERVICE="${K6_FSK_RX_SERVICE:-0}" RUSTFLAGS="${RUSTFLAGS:-} -C link-arg=-Tlink.x$PACK_CFG$INBOX_RUSTFLAGS" "$K6_CARGO" build --release --features "$FEATURES")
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
if [ "$FLASH" -gt 122880 ]; then
  echo "image needs $FLASH bytes; KD32F328 application limit is 122880 bytes" >&2
  exit 1
fi
if [ "${K6_RAM0:-0}" != 0 ]; then
  RAM0_AUDIT_MODE="$K6_RAM0"
  if [ "${K6_GP0_PGA_COMPACT_ARENA:-0}" = 1 ]; then RAM0_AUDIT_MODE=gp0-pga; fi
  # Every GP0 Sotto mic build must preserve at least a 4KiB main stack.
  # The generic legacy 2,780B floor is insufficient for live codec + ISR.
  if [ "${K6_SOTTO_MIC:-0}" = 1 ]; then
    python3 "$ROOT/tools/k6_ram0_audit.py" "$ELF" --mode "$RAM0_AUDIT_MODE" \
      --min-main-stack 4096 > "$OUT/ram0-layout.json"
  else
    python3 "$ROOT/tools/k6_ram0_audit.py" "$ELF" --mode "$RAM0_AUDIT_MODE" > "$OUT/ram0-layout.json"
  fi
fi
llvm-objcopy -O binary "$ELF" "$OUT/$IMAGE.bin"
if [ "${K6_NATIVE_INBOX:-0}" = 1 ]; then
  python3 "$ROOT/tools/k6_native_inbox_link_gate.py" "$ELF" "$OUT/$IMAGE.bin" > "$OUT/native-inbox-link-gate.json"
fi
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
