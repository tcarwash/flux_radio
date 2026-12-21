#!/bin/sh
# Target-aware UV-21 build entry point (invoked by firmware/k6-aura/build-target.sh).
# Supports full (uv21-generic) and slim modular (uv21-slim) profiles.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
UV21_REPO=${UV21_REPO:-$ROOT}
UV21_REF=${UV21_REF:-/home/tyler/dev/blowfang-uv21-reference-20261208}
TARGET=${K6_TARGET:-uv21-generic}
OUT_DIR=${UV21_OUT_DIR:-"$ROOT/build/uv21/$TARGET"}

if [ ! -d "$UV21_REPO/tools" ] || [ ! -d "$UV21_REF/radios/uv21" ]; then
  echo "UV-21 repo/reference not found (UV21_REPO=$UV21_REPO, UV21_REF=$UV21_REF)" >&2
  exit 1
fi

WITH_SURF=True
WITH_EXPLORE=True
if [ "$TARGET" = "uv21-slim" ]; then
  WITH_SURF=False
  WITH_EXPLORE=False
fi

mkdir -p "$OUT_DIR"
python3 - <<PY
import hashlib, shutil, sys
from pathlib import Path
sys.path.insert(0, "$ROOT/tools")
from k6_feature_packs import TX_PROFILES, validate_tx_profile
tx_profile = validate_tx_profile("${K6_TX_PROFILE:-ce}")
tx_band_lock = TX_PROFILES[tx_profile]["band_lock"]
sys.path.insert(0, "$UV21_REPO/tools")
import flux_uv21_reference as r

src = r.validate_source("$UV21_REF", require_sotto=False)
res = r.build(src, sotto=False, with_surf=$WITH_SURF, with_explore=$WITH_EXPLORE, tx_band_lock=tx_band_lock)
out = Path("$OUT_DIR")
shutil.copyfile(res["image"], out / "base.bin")
shutil.copyfile(Path(res["image"]).with_suffix(".elf"), out / "base.elf")
(out / "sha256.txt").write_text(res["sha256"] + "\n")
print(f"target=$TARGET build={res['build_id']} flash={res['flash_bytes']} free={res['flash_free_bytes']} sha256={res['sha256']}")
PY

if [ "$TARGET" = "uv21-slim" ]; then
  TMP_KEY=""
  if [ -n "${UV21_MOD_KEY_FILE:-}" ] && [ -f "$UV21_MOD_KEY_FILE" ]; then
    KEY_FLAG="--key-file $UV21_MOD_KEY_FILE"
  elif [ -f "$HOME/.config/flux/k6-mod.key" ]; then
    KEY_FLAG="--key-file $HOME/.config/flux/k6-mod.key"
  elif [ -f "$HOME/.config/sotto/k6-mod.key" ]; then
    KEY_FLAG="--key-file $HOME/.config/sotto/k6-mod.key"
  else
    TMP_KEY=$(mktemp "${TMPDIR:-/tmp}/uv21-placeholder-key.XXXXXX")
    trap 'rm -f "$TMP_KEY"' EXIT
    printf '736f74746f2d4b364d4f442d6b657921\n' > "$TMP_KEY"
    KEY_FLAG="--key-file $TMP_KEY"
  fi
  (
    cd "$UV21_REF"
    python3 -m modem.uv21mod build "$UV21_REPO/radios/uv21-reference/mod/explore_mod.c" $KEY_FLAG -o "$OUT_DIR/explore.u2m"
    python3 -m modem.uv21mod build "$UV21_REPO/radios/uv21-reference/mod/surf_mod.c" $KEY_FLAG -o "$OUT_DIR/surf.u2m"
    python3 -m modem.uv21mod build "$UV21_REPO/radios/uv21-reference/mod/cardlink_mod.c" $KEY_FLAG -o "$OUT_DIR/cardlink.u2m"
  )
fi
