"""Tests for the opt-in Orange K6 (0x4819) FSK and card_store capability gate."""
from pathlib import Path
import subprocess
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "firmware/k6-aura/apply-orange-fsk.py"


def make_fixture(tmp_path: Path) -> Path:
    work = tmp_path / "aura"
    (work / "src/drivers").mkdir(parents=True)
    (work / "src/app").mkdir(parents=True)
    (work / "src/cps").mkdir(parents=True)

    (work / "build.rs").write_text(
        "fn main() {\n"
        "    println!(\"cargo:rustc-check-cfg=cfg(k6_vfo_probe)\");\n"
        "}\n"
    )
    (work / "src/drivers/fd6818.rs").write_text(
        "    pub fn exit_fsk_mode(&mut self, syst: &mut SYST) {\n"
        "        self.write_reg(syst, REG_TONE_GAIN, 0x0000);\n"
        "        self.write_reg(syst, REG_FSK_PREAMBLE, 0x0000);\n"
        "    }\n"
        "    pub fn fsk_transmit(&mut self, syst: &mut SYST, data: &[u16; FSK_FRAME_LEN]) {\n"
        "        self.write_reg(syst, REG_WORK_MODE, WORK_MODE_FSK_TX_IRQ);\n"
        "        self.write_reg(\n"
        "            syst,\n"
        "            REG_FSK_CONTROL,\n"
        "            FSK_CONTROL_BASE | FSK_CONTROL_TX_FIFO_CLEAR,\n"
        "        );\n"
        "        self.write_reg(syst, REG_FSK_CONTROL, FSK_CONTROL_BASE);\n"
        "        for &word in data.iter() {\n"
        "            self.write_reg(syst, REG_FSK_FIFO, word);\n"
        "        }\n"
        "        self.write_reg(syst, REG_FSK_CONTROL, FSK_CONTROL_BASE | FSK_CONTROL_TX_EN);\n"
        "        for _ in 0..200 {\n"
        "            delay::ms(syst, 5);\n"
        "            if self.read_reg(syst, REG_STATUS) & 0x0001 != 0 {\n"
        "                break;\n"
        "            }\n"
        "        }\n"
        "        self.write_reg(syst, REG_INT_CLEAR, 0x0000);\n"
        "        self.write_reg(syst, REG_WORK_MODE, 0x0000);\n"
        "        self.write_reg(syst, REG_FSK_CONTROL, FSK_CONTROL_BASE);\n"
        "    }\n"
        "    /// True once a full raw FSK frame is ready to read.\n"
    )
    (work / "src/app/pager.rs").write_text(
        "static MOD_API: ffi::K6Api = ffi::K6Api {\n"
        "    abi: 1,\n"
        "    level: if cfg!(all(k6_config_fsk, not(k6_no_fsk_rx), feature = \"fd6818b\")) {24} "
        "else if cfg!(feature = \"fd6818b\") { 23 } else { 9 },\n"
        "};\n"
        "#[cfg(not(k6_no_fsk_rx))]\n"
        "unsafe extern \"C\" fn mod_fsk_rx_start() -> i32 {\n"
        "    #[cfg(feature = \"fd6818b\")] { 0 }\n"
        "    #[cfg(not(feature = \"fd6818b\"))] { -1 }\n"
        "}\n"
        "#[cfg(not(k6_no_fsk_rx))]\n"
        "unsafe extern \"C\" fn mod_fsk_rx_ready() -> i32 {\n"
        "    #[cfg(feature = \"fd6818b\")] { 1 }\n"
        "    #[cfg(not(feature = \"fd6818b\"))] { 0 }\n"
        "}\n"
        "#[cfg(not(k6_no_fsk_rx))]\n"
        "unsafe extern \"C\" fn mod_fsk_rx_read(words: *mut u16) -> i32 {\n"
        "    #[cfg(feature = \"fd6818b\")] { let _ = words; 0 }\n"
        "    #[cfg(not(feature = \"fd6818b\"))] { let _ = words; -1 }\n"
        "}\n"
        "#[cfg(not(k6_no_fsk_rx))]\n"
        "unsafe extern \"C\" fn mod_fsk_rx_stop() {\n"
        "    #[cfg(feature = \"fd6818b\")] {}\n"
        "}\n"
        "#[cfg(not(k6_no_fsk_rx))]\n"
        "unsafe extern \"C\" fn mod_fsk_tx_send(words: *const u16) -> i32 {\n"
        "    #[cfg(feature = \"fd6818b\")] { let _ = words; 0 }\n"
        "    #[cfg(not(feature = \"fd6818b\"))] { let _ = words; -1 }\n"
        "}\n"
        "\n/// Module card-store append.\n"
        "#[cfg(all(feature = \"spilib\", not(k6_no_fsk_rx)))]\n"
        "unsafe extern \"C\" fn mod_card_store(record: *const u8, n: u32) -> i32 { let _ = (record, n); 0 }\n"
        "// op=0 RX start, 1 RX read\n"
        "#[cfg(all(k6_config_fsk,not(k6_no_fsk_rx),feature=\"fd6818b\"))]\n"
        "unsafe extern \"C\" fn mod_fsk_configured(op:u32, ptr:*mut u16, n:u32, config:u32)->i32 {\n"
        "    let baud = config as u16;\n"
        "    let fast = baud == 4800;\n"
        "    if fast { if op != 2 || n != 33 || gain != 21 {return -1;} }\n"
        "    if fast { return unsafe {mod_fsk_tx4800(ptr)}; }\n"
        "    0\n"
        "}\n"
        "#[cfg(not(all(k6_config_fsk,not(k6_no_fsk_rx),feature=\"fd6818b\")))]\n"
        "unsafe extern \"C\" fn mod_fsk_configured(_:u32,_:*mut u16,_:u32,_:u32)->i32 {-1}\n"
    )
    (work / "src/cps/mod.rs").write_text(
        "#[cfg(all(feature = \"spilib\", not(k6_no_fsk_rx)))]\n"
        "            CMD_CARD_LIST => {}\n"
    )
    return work


def test_apply_orange_fsk_idempotent_and_gates_tx_and_4800(tmp_path: Path):
    work = make_fixture(tmp_path)
    for _ in range(2):
        subprocess.run([sys.executable, str(OVERLAY), str(work)], check=True)

    build_rs = (work / "build.rs").read_text()
    assert "cfg(k6_orange_fsk)" in build_rs
    assert "cfg(k6_orange_fsk_tx)" in build_rs

    pager = (work / "src/app/pager.rs").read_text()
    assert 'any(feature = "fd6818b", k6_orange_fsk)' in pager
    assert 'any(feature = "fd6818b", all(k6_orange_fsk, k6_orange_fsk_tx))' in pager
    assert '#[cfg(not(any(feature = "fd6818b", k6_orange_fsk_tx)))]\n    if op == 2 { return -1; }' in pager
    assert '#[cfg(feature = "fd6818b")]\n    if fast { return unsafe {mod_fsk_tx4800(ptr)}; }' in pager
    assert 'else if cfg!(all(k6_orange_fsk, not(k6_no_fsk_rx), feature = "spilib")) { 12 }' in pager

    driver = (work / "src/drivers/fd6818.rs").read_text()
    assert "pub fn fsk_transmit(&mut self, syst: &mut SYST, data: &[u16; FSK_FRAME_LEN]) -> bool {" in driver
    assert "self.write_reg(syst, REG_WORK_MODE, 0x0000);" in driver


def test_build_fd6818_rejects_tx_without_rx():
    res = subprocess.run(
        ["sh", str(ROOT / "firmware/k6-aura/build-fd6818.sh")],
        env={"PATH": "/usr/bin:/bin", "K6_ORANGE_FSK": "0", "K6_ORANGE_FSK_TX": "1"},
        capture_output=True,
        text=True,
    )
    assert res.returncode != 0
    assert "K6_ORANGE_FSK_TX requires K6_ORANGE_FSK=1" in res.stderr


def test_build_fd6818_defaults_orange_fsk_on_and_respects_no_fsk_service():
    script = (ROOT / "firmware/k6-aura/build-fd6818.sh").read_text()
    assert 'K6_ORANGE_FSK="${K6_ORANGE_FSK:-1}"' in script
    assert 'K6_ORANGE_FSK_TX="${K6_ORANGE_FSK_TX:-1}"' in script
    assert 'git clone -q "$REPO" "$WORK_REAL"' in script


def test_build_fd6818b_rejects_orange_with_fd6818b_feature():
    res = subprocess.run(
        ["sh", str(ROOT / "firmware/k6-aura/build-fd6818b.sh")],
        env={
            "PATH": "/usr/bin:/bin",
            "FEATURES": "blowfang-host,fd6818b,lean,spilib",
            "K6_AURA_RESET_GENERATED": "1",
            "K6_ORANGE_FSK": "1",
            "K6_FSK_RX_SERVICE": "1",
        },
        capture_output=True,
        text=True,
    )
    assert res.returncode != 0
    assert "K6_ORANGE_FSK is for original FD6818" in res.stderr
