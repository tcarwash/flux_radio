"""MDC1200 roger-burst removal must preserve digital modem services and storage."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "firmware/k6-aura/apply-no-mdc-roger.py"

def test_removal_and_idempotent_reused_aura(tmp_path):
    src = tmp_path / "src"
    for directory in ("device", "app", "drivers"):
        (src / directory).mkdir(parents=True)
    examples = {
        "device/radio.rs": (
            "    /// MDC1200 burst\n    Mdc1200,\n"
            "            2 => RogerTone::Mdc1200,\n"
            "    fn play_mdc1200_tone(&mut self, syst: &mut SYST) {\n"
            "        self.fd6818.enter_mdc1200_mode(syst);\n"
            "        self.fd6818.mdc1200_tone_tx(syst);\n"
            "        self.fd6818.exit_mdc1200_mode(syst);\n"
            "    }\n"
            "    fn play_roger_tone(&mut self, syst: &mut SYST) {}\n"
            "            RogerTone::Mdc1200 => self.play_mdc1200_tone(syst),\n"
        ),
        "app/settings_ops.rs": (
            "        SettingItem::Roge => clamp_step(cur, up, 0, 2),\n"
            "                    2 => \"MDC1200\",\n"
            "                    1 => \"ROGER\",\n"
        ),
        "flash_map.rs": (
            "    /// elimination tone (if any). 0 = off, 1 = roger beep, 2 = MDC1200 burst.\n"
            "            roger_tone: buf[10].min(2),\n"
            "        buf[10] = self.roger_tone;\n"
            "        buf[11] = 0;\n"
        ),
        "drivers/fd6818b.rs": (
            "/// MDC1200 roger tone\n"
            "const MDC_PREAMBLE: u16 = 0x37C3;\n"
            "const MDC_GAIN: u16 = 0x00B4;\n"
            "const MDC_LEN: usize = 14;\n"
            "const MDC_TXDATA: [u16; MDC_LEN] = [\n    0xB604, 0x37D9,\n];\n"
            "    pub fn enter_mdc1200_mode(&mut self, syst: &mut SYST) {\n"
            "        self.write_reg(syst, REG_FSK_PREAMBLE, MDC_PREAMBLE);\n"
            "    }\n\n"
            "    pub fn exit_mdc1200_mode(&mut self, syst: &mut SYST) {\n"
            "        self.write_reg(syst, REG_TONE_GAIN, 0x0000);\n"
            "    }\n\n"
            "    /// Sends the fixed MDC1200 end-of-transmission burst and blocks until\n"
            "    /// the chip reports it sent (or ~1s elapses without an ack).\n"
            "    pub fn mdc1200_tone_tx(&mut self, syst: &mut SYST) {\n"
            "        self.write_reg(syst, REG_WORK_MODE, WORK_MODE_FSK_TX_IRQ);\n"
            "    }\n"
            "    pub fn fsk_receive(&mut self, syst: &mut SYST) {}\n"
        )
    }
    examples["drivers/fd6818.rs"] = examples["drivers/fd6818b.rs"]
    for name, source in examples.items():
        (src / name).write_text(source)

    def apply():
        subprocess.run([sys.executable, str(PATCH), str(tmp_path)],
                       capture_output=True, check=True)

    apply()
    first = {name: (src / name).read_text() for name in examples}
    apply()
    assert first == {name: (src / name).read_text() for name in examples}
    assert "Mdc1200" not in first["device/radio.rs"]
    assert "play_roger_tone" in first["device/radio.rs"]
    assert '2 => "MDC1200"' not in first["app/settings_ops.rs"]
    assert "Roge => clamp_step(cur, up, 0, 1)" in first["app/settings_ops.rs"]
    assert "roger_tone: if buf[10] == 1 { 1 } else { 0 }" in first["flash_map.rs"]
    assert "buf[10] = if self.roger_tone == 1 { 1 } else { 0 }" in first["flash_map.rs"]
    assert "buf[11] = 0" in first["flash_map.rs"]
    assert "pub fn fsk_receive" in first["drivers/fd6818b.rs"]
    assert "mdc1200_tone_tx" not in first["drivers/fd6818b.rs"]

def test_host_formatter_rogertone_and_patcher_invariants():
    c = (ROOT / "c/k6/settings_page.c").read_text()
    assert 'case S_Roge:s=v==1?"ROGER":"OFF";break;' in c
    assert 'v==2?"MDC1200"' not in c
    build = (ROOT / "firmware/k6-aura/build-fd6818b.sh").read_text()
    assert 'apply-no-mdc-roger.py' in build
    el_power = (ROOT / "firmware/k6-aura/apply-el-power.py").read_text()
    assert "Roge => clamp_step(cur, up, 0, 1)" in el_power
