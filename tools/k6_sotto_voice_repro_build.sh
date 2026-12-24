#!/bin/sh
# OFFLINE research-only: reproduce compact K6 Sotto GP0/KUL2 firmware with
# the normal pinned Aura builder. NEVER install/flash this image on radio.
# Run in a dedicated Git worktree named flux-sotto-voice-build-*.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
case "$(basename "$ROOT")" in
  flux-sotto-voice-build-*) ;;
  *) echo 'Refusing to mutate a non-isolated Flux worktree. Use flux-sotto-voice-build-<label>.' >&2; exit 2;;
esac
[ -z "${K6_MOD_KEY_FILE:-}" ] || {
  echo 'Research builder must not use a module signing key' >&2; exit 2;
}
PIN=598f1bce87c22ebada2b9d0d1fcfd89107b33a09
[ -d "$ROOT/sotto/.git" ] || [ -f "$ROOT/sotto/.git" ] || {
  echo 'Initialize the pinned Sotto Git submodule first (git submodule update --init)' >&2; exit 2;
}
[ "$(git -C "$ROOT/sotto" rev-parse HEAD)" = "$PIN" ] || {
  echo 'Sotto submodule pin differs; refusing unqualified codec build' >&2; exit 2;
}
LABEL=${1:-20261206}
case "$LABEL" in ''|*[!a-zA-Z0-9_-]*) echo 'Output label must be alphanumeric, underscore or dash' >&2; exit 2;; esac
# K6_SOTTO_TARGET=fd6818 builds for the original FD6818 (0x4819, the Orange K6).
TARGET=${K6_SOTTO_TARGET:-fd6818b}
case "$TARGET" in
  fd6818b) FEATURES=blowfang-host,fd6818b,lean,spilib,txdog-quiet ;;
  fd6818) FEATURES=blowfang-host,lean,spilib,txdog-quiet ;;
  *) echo 'K6_SOTTO_TARGET must be fd6818b or fd6818' >&2; exit 2;;
esac
WORK="$ROOT/firmware/k6-aura/build/aura-$TARGET-port"
REV=c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac
if [ -d "$WORK/.git" ]; then
  [ "$(git -C "$WORK" rev-parse HEAD)" = "$REV" ] &&
  [ -z "$(git -C "$WORK" symbolic-ref -q --short HEAD || true)" ] || {
    echo 'Existing generated Aura tree is not pinned/detached: no source mutation' >&2; exit 2;
  }
  [ "${K6_AURA_RESET_GENERATED:-0}" = 1 ] || {
    echo 'Generated Aura already exists: set K6_AURA_RESET_GENERATED=1 ONLY in your isolated worktree' >&2; exit 2;
  }
fi
# Do not inherit feature flags from a default/full radio build. These are
# deliberately reduced UI capabilities; do not enable other packs here.
export K6_AURA_FEATURES=$FEATURES
export K6_NATIVE_INBOX=0 K6_USER_STORE=0 K6_RAM0=1 K6_FONT_SUBSET=1
export K6_NATIVE_FM=1 K6_RASTER_BOOT=0 K6_C_LTO=0
export K6_MODE_REGISTRY=1 K6_PACKET_MAILBOX=1
export K6_SCAN_SERVICE=0 K6_FSK_RX_SERVICE=0 K6_SOTTO_SERVICE=0
export K6_SOTTO_RESOURCES=1 K6_SOTTO_ASYNC_FSK=1 K6_SOTTO_MIC=1
export K6_SOTTO_VOICE_RAM_LAB=1 K6_SOTTO_VOICE_CATALOG_LAB=1
export K6_SOTTO_GP0_FAST_ISR=1 K6_SOTTO_GP0_PGA_SWEEP=1 K6_SOTTO_GP0_CLOCK_7500=1
export K6_SOTTO_GP0_GATE=${K6_SOTTO_GP0_GATE:-0}
export K6_LIVE_SERIAL=1 K6_REMOTE_UI=1 K6_LEAN_TXDOG=1
export K6_OTA_SERVICE=0 K6_MODULE_REMOVE=1 K6_SYSTEM_INSTALL=0
export K6_OUT="$ROOT/firmware/k6-aura/out-voice-kul2-repro-$LABEL"
export K6_IMAGE_NAME="flux-sotto-voice-kul2-repro-$LABEL"
mkdir -p "$K6_OUT"
cd "$ROOT"
if ! sh "firmware/k6-aura/build-$TARGET.sh" > "$K6_OUT/normal-builder.log" 2>&1; then
  tail -35 "$K6_OUT/normal-builder.log" >&2
  exit 1
fi
ELF="$WORK/target/thumbv6m-none-eabi/release/aura"
llvm-objdump -d "$ELF" | sed -n '/<kl_locate>:/,/^$/p' | grep -q '<ku_locate_ro>' || {
  echo 'Missing linked read-only KUL2 locator: refusing this research build' >&2; exit 1;
}
python3 - "$ELF" "$K6_OUT/$K6_IMAGE_NAME.bin" "$K6_OUT/manifest.json" "$PIN" "$REV" "$FEATURES" <<'PY'
from pathlib import Path
import hashlib,json,subprocess,sys,tempfile
elf,image,manifest=map(Path,sys.argv[1:4]);pin,rev,features=sys.argv[4:]
with tempfile.TemporaryDirectory(prefix='sotto-repro-elf-') as d:
    data=Path(d)/'linked.bin'
    subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(data)],check=True)
    assert data.read_bytes()==image.read_bytes(),'ELF/image mismatch'
raw=image.read_bytes()
layout=json.loads((image.parent/'ram0-layout.json').read_text())
assert layout['arena_bytes']==14976 and layout['ram0_free']>=256 and layout['stack_reservation']>=4096
assert len(raw)<=122880
meta=dict(schema=1,offline_research_only=True,safe_for_hardware_flash=False,
          actual_rf_tested=False,packed_library_mutated=False,
          source_git=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
          sotto_pin=pin,aura_pin=rev,flash_bytes=len(raw),
          image_sha256=hashlib.sha256(raw).hexdigest(),ram0_layout=layout,
          features=features,
          native_inbox=False,user_store_ui=False,scan_service=False,
          gp0_clock_weight=7500,packed_sotto_resources=True)
manifest.write_text(json.dumps(meta,indent=2,sort_keys=True)+'\n')
print(json.dumps(meta,indent=2,sort_keys=True))
PY
