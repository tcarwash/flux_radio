"""Guard against reintroducing voice inversion through reused Aura overlays."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "firmware/k6-aura/apply-no-voice-scrambler.py"


def test_voice_scrambler_removed_without_changing_stored_settings_abi(tmp_path):
    src = tmp_path / "src"
    for d in ("app", "device", "drivers"):
        (src / d).mkdir(parents=True, exist_ok=True)
    examples = {
        "app/settings.rs": (
            "pub enum SettingItem {\n    Scrm,\n}\n"
            "pub const SETTINGS_ORDER: [SettingItem; 57] = [\n"
            "    SettingItem::Scrm,\n];\n"
            "SettingItem::Scrm => \"SCRM\",\n"
        ),
        "app/settings_ops.rs": (
            "        SettingItem::Scrm => app.settings.scramble_level as i32,\n"
            "        SettingItem::Scrm => clamp_step(cur, up, 0, 3),\n"
            "        SettingItem::Scrm => {\n"
            "            app.settings.scramble_level = v as u8;\n"
            "            app.radio.set_scramble_level(syst, v as u8);\n"
            "        }\n"
            "        #[cfg(not(k6_settings_page))]\n"
            "        SettingItem::Scrm => {\n"
            "            let v = current_value(app, item);\n"
            "            if v == 0 {\n"
            "                let _ = w.write_str(\"OFF\");\n"
            "            } else {\n"
            "                let _ = { signed_field(w,v,false); Ok::<(),core::fmt::Error>(()) };\n"
            "            }\n"
            "        }\n"
            "        SettingItem::Scrm => 20,\n"
        ),
        "flash_map.rs": (
            "    /// `scarmble`: voice-inversion scramble group, 0 (off) - 3.\n"
            "    pub scramble_level: u8,\n"
            "        scramble_level: 0,\n"
            "            scramble_level: buf[11],\n"
            "        buf[11] = self.scramble_level;\n"
            "        buf[12] = self.contrast;\n"
        ),
        "device/radio.rs": (
            "    scramble_level: u8,\n"
            "            scramble_level: 0,\n"
            "    pub fn set_scramble_level(&mut self, syst: &mut SYST, level: u8) {\n"
            "        self.scramble_level = level;\n"
            "        self.fd6818.set_scramble(syst, level);\n"
            "    }\n"
            "        self.fd6818.set_scramble(syst, self.scramble_level);\n"
        ),
        "app/mod.rs": (
            "        radio.set_scramble_level(syst, settings.scramble_level);\n"
            "        self.radio.set_scramble_level(syst, 0);\n"
        ),
        "drivers/fd6818.rs": (
            "/// Voice-inversion scramble groups.\n"
            "/// FIXME: the 4th value\n"
            "const SCRAMBLE_TABLE: [u16; 3] = [0x8517, 0x770E, 0x7A90];\n"
            "/// `REG_DEVIATION` value while a scramble group is active (vs\n"
            "/// `DEVIATION_VALUE` normally).\n"
            "const DEVIATION_SCRAMBLE_VALUE: u16 = 0x0450;\n"
            "    /// Selects a voice-inversion scramble group. `group == 0` turns\n"
            "    /// scrambling off; `1..=3` selects a group\n"
            "    pub fn set_scramble(&mut self, syst: &mut SYST, group: u8) {\n"
            "        let scramble_reg = self.read_reg(syst, REG_SCRAMBLE);\n"
            "        if group == 0 {\n"
            "            self.write_reg(syst, REG_SCRAMBLE, scramble_reg & !0x0002);\n"
            "        }\n"
            "    }\n"
            "        let scramble = self.read_reg(syst, REG_SCRAMBLE) & !0x0002;\n"
            "        self.write_reg(syst, REG_SCRAMBLE, scramble);\n"
        ),
    }
    examples["drivers/fd6818b.rs"] = examples["drivers/fd6818.rs"]
    for relative, source in examples.items():
        (src / relative).write_text(source)
    def apply():
        subprocess.run([sys.executable, str(PATCH), str(tmp_path)], check=True, capture_output=True)
    apply()
    first = {p: (src / p).read_text() for p in examples}
    apply()
    assert first == {p: (src / p).read_text() for p in examples}
    for name, value in first.items():
        assert "scramble_level" not in value, name
        assert "set_scramble(" not in value, name
    assert "SCRM" not in first["app/settings.rs"]
    assert "SETTINGS_ORDER: [SettingItem; 56]" in first["app/settings.rs"]
    assert "buf[11] = 0;" in first["flash_map.rs"]
    assert "buf[12] = self.contrast" in first["flash_map.rs"]
    assert "self.write_reg(syst, REG_SCRAMBLE, scramble);" in first["drivers/fd6818b.rs"]


def test_legacy_page_id_reserved_but_not_rendered():
    sys.path.insert(0, str(ROOT / "tools"))
    from k6_settings_page import NAMES
    assert NAMES.index("Scrm") == 20  # do not renumber older page field IDs
    assert "if n != 'Scrm'" in (ROOT / "firmware/k6-aura/apply-settings-page.py").read_text()
    assert "S_Scrm" not in (ROOT / "c/k6/settings_page.c").read_text()
    assert "apply-no-voice-scrambler.py" in (ROOT / "firmware/k6-aura/build-fd6818b.sh").read_text()
    api = (ROOT / "c/k6/k6_mod.h").read_text()
    assert "KM_SETTINGS_SCRAMBLE" not in api
    assert "#define KM_SETTINGS_RESERVED_11 11u" in api
