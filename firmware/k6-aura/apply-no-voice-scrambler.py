#!/usr/bin/env python3
"""Remove selectable analog voice inversion from generated Aura without changing settings ABI.

Run after the other Aura overlays, which may reintroduce the upstream UI or
radio calls. Idempotent across reused generated checkouts. This does NOT
remove the unrelated FSK packet whitening/scrambler register configuration.
"""
from pathlib import Path
import re
import sys

root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "build/aura-fd6818b-port"
src = root / "src"

def update(rel, fn):
    p = src / rel
    old = p.read_text()
    new = fn(old)
    if old != new:
        p.write_text(new)

def remove_lines(s, patterns):
    for pat in patterns:
        s = re.sub(r"(?m)^\s*" + pat + r"[^\n]*\n", "", s)
    return s

def settings(s):
    s = re.sub(r"(?m)^\s*Scrm,\n", "", s)
    s = re.sub(r"(?m)^\s*SettingItem::Scrm,\n", "", s)
    s = re.sub(r'(?m)^\s*SettingItem::Scrm\s*=>\s*"SCRM",\n', "", s)
    s = s.replace("SETTINGS_ORDER: [SettingItem; 57]", "SETTINGS_ORDER: [SettingItem; 56]")
    assert "Scrm" not in s and "SCRM" not in s, "settings UI retains SCRM"
    return s

def settings_ops(s):
    s = re.sub(r"(?m)^\s*SettingItem::Scrm\s*=>\s*app\.settings\.scramble_level as i32,\n", "", s)
    s = re.sub(r"(?m)^\s*SettingItem::Scrm\s*=>\s*clamp_step\(cur, up, 0, 3\),\n", "", s)
    s = re.sub(r"(?ms)^        SettingItem::Scrm\s*=>\s*\{\n            app\.settings\.scramble_level = v as u8;\n            app\.radio\.set_scramble_level\(syst, v as u8\);\n        \}\n", "", s)
    s = re.sub(r"(?ms)^        #\[cfg\(not\(k6_settings_page\)\)\]\n        SettingItem::Scrm\s*=>\s*\{\n.*?^        \}\n", "", s)
    s = re.sub(r"(?m)^\s*SettingItem::Scrm\s*=>\s*20,\n", "", s)
    assert "Scrm" not in s and "scramble_level" not in s, "settings ops retains SCRM"
    return s

def flash_map(s):
    s = re.sub(r'(?m)^\s*/// `scarmble`:[^\n]*\n', "", s)
    s = re.sub(r"(?m)^\s*pub scramble_level: u8,\n", "", s)
    s = re.sub(r"(?m)^\s*scramble_level: 0,\n", "", s)
    s = re.sub(r"(?m)^\s*scramble_level: buf\[11\],\n", "", s)
    s = s.replace("buf[11] = self.scramble_level;", "buf[11] = 0; // former SCRM byte, retained for settings layout")
    assert "scramble_level" not in s
    return s

def radio(s):
    s = re.sub(r"(?m)^\s*scramble_level: u8,\n", "", s)
    s = re.sub(r"(?m)^\s*scramble_level: 0,\n", "", s)
    s = re.sub(r"(?ms)^    pub fn set_scramble_level\(&mut self, syst: &mut SYST, level: u8\) \{\n.*?^    \}\n", "", s)
    s = re.sub(r"(?m)^\s*self\.fd6818\.set_scramble\(syst, self\.scramble_level\);\n", "", s)
    assert "scramble_level" not in s and "set_scramble(" not in s
    return s

def app_mod(s):
    s = re.sub(r"(?m)^\s*(?:self\.)?radio\.set_scramble_level\(syst, [^;]*\);\n", "", s)
    assert "set_scramble_level" not in s
    return s

def driver(s):
    s = re.sub(r"(?ms)^/// Voice-inversion scramble groups\.\n.*?^const DEVIATION_SCRAMBLE_VALUE: u16 = 0x0450;\n", "", s)
    s = re.sub(r"(?ms)^    /// Selects a voice-inversion scramble group\..*?^    \}\n", "", s)
    # Keep the explicit REG_SCRAMBLE bit-clear in chip init. This also
    # ensures an old stored settings value cannot turn inversion back on.
    assert "SCRAMBLE_TABLE" not in s and "pub fn set_scramble(" not in s
    assert "let scramble = self.read_reg(syst, REG_SCRAMBLE) & !0x0002;" in s
    return s

update("app/settings.rs", settings)
update("app/settings_ops.rs", settings_ops)
update("flash_map.rs", flash_map)
update("device/radio.rs", radio)
update("app/mod.rs", app_mod)
for driver_name in ("drivers/fd6818.rs", "drivers/fd6818b.rs"):
    update(driver_name, driver)
print("Applied voice scrambler removal (settings byte 11 reserved, chip reset retained)")
