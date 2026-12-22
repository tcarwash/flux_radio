"""The boot-message fallback must show the Flux splash, never Aura's own greeting."""
import re
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "firmware/k6-aura/apply-flux-branding.py"

# The parts of Aura's ui/boot.rs that the boot() transform anchors on.
AURA_BOOT = '''#[cfg(not(feature = "pager-only"))]
/// Falls back to a generic greeting when the user hasn't set custom text.
fn text_lines(settings: &Settings) -> (&str, &str) {
    let l1 = ascii_line(&settings.boot_text_line1);
    let l2 = ascii_line(&settings.boot_text_line2);
    if l1.is_empty() && l2.is_empty() {
        ("UV-K6x", "Aura")
    } else {
        (l1, l2)
    }
}

/// Boot display mode 3: stored logo bitmap.
fn put<D>(lcd: &mut D, font: &MonoFont, x: i32, y: i32, text: &str, c: BinaryColor)
{}
    draw_firmware_banner(lcd, "UV-K6x Aura", 40);

/// Boot display mode 2: two lines of custom text.
pub fn draw_message<D>(lcd: &mut D, settings: &Settings)
{
    let (l1, l2) = text_lines(settings);
    draw_headlines(lcd, l1, l2);
}

/// Boot display mode 1: "VOLTAGE" / actual battery voltage, f4hwn-style.
'''


def boot_transform():
    # The script edits the generated tree at import time, so load only its functions.
    source = SCRIPT.read_text().split('\nedit("ui/boot.rs", boot)')[0]
    scope = {"__file__": str(SCRIPT)}
    exec(compile(source, str(SCRIPT), "exec"), scope)
    return scope["boot"]


def test_empty_boot_message_draws_flux_splash():
    out = boot_transform()(AURA_BOOT)
    assert '"Aura"' not in out and "UV-K6x" not in out and "text_lines" not in out
    body = re.search(r"pub fn draw_message.*?\n}\n", out, re.DOTALL).group()
    assert re.search(r"l1\.is_empty\(\) && l2\.is_empty\(\) \{\s*draw_flux_splash\(lcd, settings\);", body)
    assert "draw_headlines(lcd, l1, l2);" in body  # custom text still wins


def test_boot_transform_is_idempotent():
    boot = boot_transform()
    once = boot(AURA_BOOT)
    assert boot(once) == once
