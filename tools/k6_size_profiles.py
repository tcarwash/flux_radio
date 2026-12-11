"""Pinned, exact K6 size profile admitted for receipt and compatibility preflight only."""
from copy import deepcopy

PROFILE_ID = "fd6818b-threepack-release-20261210"
FLASH_LIMIT_BYTES = 122_368
MODULE_API_MAX = 24

# This profile is deliberately non-configurable: a different pack set, storage
# feature, or compiler profile needs a new measured receipt and release review.
BUILD_ENV = {
    "K6_SIZE_PROFILE": PROFILE_ID,
    "K6_NATIVE_INBOX": "1",
    "K6_INBOX_TIM17_PWM": "1",
    "K6_INBOX_LED_BREATHE": "0",
    "K6_INBOX_TIM3_PWM": "0",
    "K6_LIVE_SERIAL": "1",
    "K6_REMOTE_UI": "1",
    "K6_SCAN_DSP": "1",
    "K6_SCAN_SERVICE": "1",
    "K6_FSK_RX_SERVICE": "0",
    "K6_CONFIG_FSK": "0",
    "K6_DESIGNER_SERVICE": "1",
    "K6_LEGACY_HOST_RUNTIME": "0",
    "K6_SCAN_FFT_PAGE": "0",
    "K6_SURF_DRAW_PAGE": "0",
    "K6_FOREGROUND_PAGES": "1",
    "K6_THEME_PAGE": "1",
    "K6_CHANNEL_PAGE": "1",
    "K6_SETTINGS_PAGE": "1",
    "K6_USER_STORE": "1",
    "K6_MEMORY_BANK": "1",
    "K6_SYSTEM_INSTALL": "1",
    "K6_SYSTEM_DEMO": "0",
    "K6_IQ_PAGE": "0",
    "K6_SERIAL_IQ": "0",
    "K6_SERIAL_LAB": "0",
    "K6_SERIAL_TRANSPORT": "1",
    "K6_RAM0": "stack",
    "K6_NATIVE_FM": "0",
    "K6_OTA_SERVICE": "0",
    "K6_SOTTO_SERVICE": "0",
    "K6_C_LTO": "2",
    "K6_PLUGIN_LTO": "1",
    "K6_FONT_SUBSET": "1",
    "K6_RASTER_BOOT": "1",
    "K6_COMPACT_UI": "1",
    "K6_RASTER_PACKBITS": "1",
    "K6_LEAN_TXDOG": "1",
    "K6_VFO_PROBE": "0",
    "K6_VFO_SPI_PROBE": "0",
    "K6_VFO_SELECTOR": "0",
    "K6_SCHEDULED_PROBE": "0",
    "K6_EL_POWER": "0",
    "K6_HEALTH_TELEMETRY": "0",
    "RUSTFLAGS": "-A warnings -C opt-level=z",
}

PROFILE = {
    "id": PROFILE_ID,
    "target": "fd6818b",
    "packs": ["base", "scan", "designer"],
    "theme": "flux",
    "tx_profile": "ce",
    "iq": False,
    "flash_limit_bytes": FLASH_LIMIT_BYTES,
    "module_api_max": MODULE_API_MAX,
}


def get(profile_id):
    if profile_id is None:
        return None
    if profile_id != PROFILE_ID:
        raise ValueError(f"unknown K6 size profile: {profile_id}")
    return deepcopy(PROFILE)


def validate(profile_id, plan, *, iq, theme, tx_profile):
    profile = get(profile_id)
    if profile is None:
        return None
    if plan["target"] != profile["target"] or plan["packs"] != profile["packs"]:
        raise ValueError(f"{profile_id} requires exactly Base + Scan + Designer")
    if iq is not False:
        raise ValueError(f"{profile_id} requires --no-iq")
    if theme != profile["theme"] or tx_profile != profile["tx_profile"]:
        raise ValueError(f"{profile_id} requires the Flux theme and CE transmit profile")
    return profile


def build_environment(environment, profile, cargo_features):
    """Clear ambient feature switches, then apply the one measured build setup."""
    env = environment.copy()
    toolchain_keys = {
        "K6_CC", "K6_AR", "K6_OBJCOPY", "K6_ATFE", "K6_CARGO",
        "K6_OUT", "K6_TOOLCHAIN",
    }
    for key in list(env):
        if key.startswith("K6_") and key not in toolchain_keys:
            env.pop(key)
        elif key.startswith("CARGO_PROFILE_") or key in {
            "CARGO_ENCODED_RUSTFLAGS", "RUSTC", "RUSTC_WRAPPER",
        }:
            env.pop(key)
    env.update(BUILD_ENV)
    env["K6_AURA_FEATURES"] = ",".join(cargo_features)
    env["K6_THEME"] = profile["theme"]
    env["K6_TX_PROFILE"] = profile["tx_profile"]
    env["K6_IMAGE_NAME"] = "flux-fd6818b-pack"
    env.pop("K6_FLUX_ART_DIR", None)
    env.pop("K6_MOD_KEY_FILE", None)
    return env


def receipt_gates():
    return dict(sorted(BUILD_ENV.items()))
