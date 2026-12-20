#!/usr/bin/env python3
"""Opt-in FSK RX and card_store capability gate for original FD6818 (0x4819, Orange K6).

Keeps FSK TX strictly behind a separate opt-in cfg (`k6_orange_fsk_tx`), keeps
4800-baud TX (`mod_fsk_tx4800`) restricted to FD6818B (0x4829), and leaves
default FD6818B and default Orange K6 builds unchanged.

Run after apply-pack-service-gates.py, apply-configurable-fsk.py, and API-level
overlays (apply-live-serial.py / apply-mode-registry.py / apply-packet-mailbox.py).
Idempotent: a second run makes no further changes.
"""
from pathlib import Path
import sys

work = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "build/aura-fd6818b-port"


def replace_once(text: str, old: str, new: str, label: str) -> str:
    n = text.count(old)
    if n != 1:
        raise SystemExit(f"apply-orange-fsk: expected one match for {label}, got {n}")
    return text.replace(old, new, 1)


def patch_build_rs(path: Path) -> None:
    text = path.read_text()
    anchor = "fn main() {\n"
    if anchor not in text:
        raise SystemExit("apply-orange-fsk: build.rs fn main() anchor not found")
    add = ""
    for cfg in ("k6_orange_fsk", "k6_orange_fsk_tx"):
        line = f'    println!("cargo:rustc-check-cfg=cfg({cfg})");\n'
        if line not in text:
            add += line
    if add:
        text = replace_once(text, anchor, anchor + add, "build.rs fn main()")
        path.write_text(text)


def patch_fd6818_driver(path: Path) -> None:
    text = path.read_text()

    exit_old = (
        "    pub fn exit_fsk_mode(&mut self, syst: &mut SYST) {\n"
        "        self.write_reg(syst, REG_TONE_GAIN, 0x0000);\n"
        "        self.write_reg(syst, REG_FSK_PREAMBLE, 0x0000);\n"
        "    }"
    )
    exit_new = (
        "    pub fn exit_fsk_mode(&mut self, syst: &mut SYST) {\n"
        "        // Stop RX before clearing its mode-specific settings. Leaving REG_WORK_MODE at\n"
        "        // WORK_MODE_FSK_RX makes subsequent status reads look like fresh FSK frames.\n"
        "        self.write_reg(syst, REG_FSK_CONTROL, FSK_CONTROL_BASE);\n"
        "        self.write_reg(syst, REG_WORK_MODE, 0x0000);\n"
        "        self.write_reg(syst, REG_INT_CLEAR, 0x0000);\n"
        "        self.write_reg(syst, REG_TONE_GAIN, 0x0000);\n"
        "        self.write_reg(syst, REG_FSK_PREAMBLE, 0x0000);\n"
        "    }"
    )
    if "self.write_reg(syst, REG_WORK_MODE, 0x0000);" not in text or exit_old in text:
        if exit_old in text:
            text = replace_once(text, exit_old, exit_new, "fd6818.rs exit_fsk_mode")
        elif exit_new not in text:
            raise SystemExit("apply-orange-fsk: fd6818.rs exit_fsk_mode anchor not found")

    tx_sig_old = "    pub fn fsk_transmit(&mut self, syst: &mut SYST, data: &[u16; FSK_FRAME_LEN]) {"
    tx_sig_new = "    pub fn fsk_transmit(&mut self, syst: &mut SYST, data: &[u16; FSK_FRAME_LEN]) -> bool {"
    if tx_sig_new not in text:
        text = replace_once(text, tx_sig_old, tx_sig_new, "fd6818.rs fsk_transmit signature")
        tx_setup_old = (
            "        self.write_reg(syst, REG_WORK_MODE, WORK_MODE_FSK_TX_IRQ);\n"
            "        self.write_reg(\n"
            "            syst,\n"
            "            REG_FSK_CONTROL,\n"
            "            FSK_CONTROL_BASE | FSK_CONTROL_TX_FIFO_CLEAR,\n"
            "        );"
        )
        tx_setup_new = (
            "        self.write_reg(syst, REG_WORK_MODE, WORK_MODE_FSK_TX_IRQ);\n"
            "        self.write_reg(syst, REG_FSK_PREAMBLE, 0x00C1);\n"
            "        self.write_reg(syst, REG_TONE_GAIN, 0x00E0);\n"
            "        self.write_reg(syst, REG_FSK_BAUD, FSK_BAUD_1200);\n"
            "        self.write_reg(syst, REG_FSK_5C, FSK_5C_VALUE);\n"
            "        self.write_reg(syst, REG_FSK_5D, FSK_5D_VALUE);\n"
            "        self.write_reg(\n"
            "            syst,\n"
            "            REG_FSK_CONTROL,\n"
            "            FSK_CONTROL_BASE | FSK_CONTROL_TX_FIFO_CLEAR,\n"
            "        );"
        )
        tx_end_old = (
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
            "    }"
        )
        tx_end_new = (
            "        self.write_reg(syst, REG_FSK_CONTROL, FSK_CONTROL_BASE | FSK_CONTROL_TX_EN);\n"
            "        let mut complete = false;\n"
            "        for _ in 0..200 {\n"
            "            delay::ms(syst, 5);\n"
            "            if self.read_reg(syst, REG_STATUS) & 0x0001 != 0 {\n"
            "                complete = true;\n"
            "                break;\n"
            "            }\n"
            "        }\n"
            "        self.write_reg(syst, REG_INT_CLEAR, 0x0000);\n"
            "        self.write_reg(syst, REG_WORK_MODE, 0x0000);\n"
            "        self.write_reg(syst, REG_FSK_CONTROL, FSK_CONTROL_BASE);\n"
            "        complete\n"
            "    }"
        )
        start = text.index(tx_sig_new)
        end = text.index("\n    /// True once a full raw FSK frame is ready to read.", start)
        fn_body = text[start:end]
        fn_body = replace_once(fn_body, tx_setup_old, tx_setup_new, "fd6818.rs fsk_transmit setup")
        fn_body = replace_once(fn_body, tx_end_old, tx_end_new, "fd6818.rs fsk_transmit completion")
        text = text[:start] + fn_body + text[end:]

    path.write_text(text)


def patch_fn_cfgs(text: str, sig: str, end_marker: str, old_pos: str, new_pos: str, old_neg: str | None, new_neg: str | None) -> str:
    start = text.find(sig)
    if start < 0:
        raise SystemExit(f"apply-orange-fsk: missing function {sig!r}")
    end = text.find(end_marker, start + len(sig))
    if end < 0:
        raise SystemExit(f"apply-orange-fsk: missing end marker after {sig!r}")
    body = text[start:end]
    if new_pos not in body:
        body = replace_once(body, old_pos, new_pos, f"{sig} positive cfg")
    if old_neg and new_neg and new_neg not in body:
        body = replace_once(body, old_neg, new_neg, f"{sig} negative cfg")
    return text[:start] + body + text[end:]


def patch_pager_rs(path: Path) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")

    rx_pos_old = '#[cfg(feature = "fd6818b")]'
    rx_pos_new = '#[cfg(any(feature = "fd6818b", k6_orange_fsk))]'
    rx_neg_old = '#[cfg(not(feature = "fd6818b"))]'
    rx_neg_new = '#[cfg(not(any(feature = "fd6818b", k6_orange_fsk)))]'

    tx_pos_new = '#[cfg(any(feature = "fd6818b", all(k6_orange_fsk, k6_orange_fsk_tx)))]'
    tx_neg_new = '#[cfg(not(any(feature = "fd6818b", all(k6_orange_fsk, k6_orange_fsk_tx))))]'

    # Level 10 FSK RX callbacks (already wrapped in #[cfg(not(k6_no_fsk_rx))]).
    for sig, end_m in (
        ("#[cfg(not(k6_no_fsk_rx))]\nunsafe extern \"C\" fn mod_fsk_rx_start() -> i32 {", "\n#[cfg(not(k6_no_fsk_rx))]\nunsafe extern \"C\" fn mod_fsk_rx_ready()"),
        ("#[cfg(not(k6_no_fsk_rx))]\nunsafe extern \"C\" fn mod_fsk_rx_ready() -> i32 {", "\n#[cfg(not(k6_no_fsk_rx))]\nunsafe extern \"C\" fn mod_fsk_rx_read("),
        ("#[cfg(not(k6_no_fsk_rx))]\nunsafe extern \"C\" fn mod_fsk_rx_read(words: *mut u16) -> i32 {", "\n#[cfg(not(k6_no_fsk_rx))]\nunsafe extern \"C\" fn mod_fsk_rx_stop()"),
    ):
        text = patch_fn_cfgs(text, sig, end_m, rx_pos_old, rx_pos_new, rx_neg_old, rx_neg_new)

    text = patch_fn_cfgs(
        text,
        "#[cfg(not(k6_no_fsk_rx))]\nunsafe extern \"C\" fn mod_fsk_rx_stop() {",
        "\n}\n",
        rx_pos_old,
        rx_pos_new,
        None,
        None,
    )

    # Level 11 fixed-frame FSK TX stays strictly opt-in on Orange K6.
    text = patch_fn_cfgs(
        text,
        "#[cfg(not(k6_no_fsk_rx))]\nunsafe extern \"C\" fn mod_fsk_tx_send(words: *const u16) -> i32 {",
        "\n/// Module card-store append.",
        rx_pos_old,
        tx_pos_new,
        rx_neg_old,
        tx_neg_new,
    )

    # Level 12 card_store is already gated by spilib + not(k6_no_fsk_rx) (no fd6818b gate).
    if '#[cfg(all(feature = "spilib", not(k6_no_fsk_rx)))]\nunsafe extern "C" fn mod_card_store(' not in text:
        raise SystemExit("apply-orange-fsk: expected pack-gated mod_card_store (spilib + not(k6_no_fsk_rx))")

    # Level 24 configurable FSK: allow RX on Orange K6; keep TX behind k6_orange_fsk_tx; keep 4800 B-chip only.
    cfg_on_old = '#[cfg(all(k6_config_fsk,not(k6_no_fsk_rx),feature="fd6818b"))]\nunsafe extern "C" fn mod_fsk_configured('
    cfg_on_new = '#[cfg(all(k6_config_fsk,not(k6_no_fsk_rx),any(feature="fd6818b",k6_orange_fsk)))]\nunsafe extern "C" fn mod_fsk_configured('
    if cfg_on_new not in text:
        text = replace_once(text, cfg_on_old, cfg_on_new, "mod_fsk_configured cfg")

    cfg_off_old = '#[cfg(not(all(k6_config_fsk,not(k6_no_fsk_rx),feature="fd6818b")))]\nunsafe extern "C" fn mod_fsk_configured('
    cfg_off_new = '#[cfg(not(all(k6_config_fsk,not(k6_no_fsk_rx),any(feature="fd6818b",k6_orange_fsk))))]\nunsafe extern "C" fn mod_fsk_configured('
    if cfg_off_new not in text:
        text = replace_once(text, cfg_off_old, cfg_off_new, "mod_fsk_configured stub cfg")

    tx_gate_anchor = "    if fast { if op != 2 || n != 33 || gain != 21 {return -1;} }"
    tx_gate_new = (
        tx_gate_anchor + "\n"
        '    #[cfg(not(feature = "fd6818b"))]\n'
        "    if fast { return -1; }\n"
        '    #[cfg(not(any(feature = "fd6818b", k6_orange_fsk_tx)))]\n'
        "    if op == 2 { return -1; }"
    )
    if '#[cfg(not(any(feature = "fd6818b", k6_orange_fsk_tx)))]' not in text:
        text = replace_once(text, tx_gate_anchor, tx_gate_new, "mod_fsk_configured TX/4800 gate")

    fast_call_old = "    if fast { return unsafe {mod_fsk_tx4800(ptr)}; }"
    fast_call_new = '    #[cfg(feature = "fd6818b")]\n    if fast { return unsafe {mod_fsk_tx4800(ptr)}; }'
    if fast_call_new not in text:
        text = replace_once(text, fast_call_old, fast_call_new, "mod_fsk_tx4800 cfg guard")

    # Promote MOD_API.level on Orange K6 without altering any fd6818b branch.
    api_anchor = "static MOD_API: ffi::K6Api = ffi::K6Api {"
    if text.count(api_anchor) != 1:
        raise SystemExit("apply-orange-fsk: MOD_API table anchor not unique")
    a = text.index(api_anchor)
    b = text.find("\n};", a)
    if b < 0:
        raise SystemExit("apply-orange-fsk: MOD_API table closing brace not found")
    table = text[a:b]
    old_24 = 'cfg!(all(k6_config_fsk, not(k6_no_fsk_rx), feature = "fd6818b")) {24}'
    new_24 = 'cfg!(all(k6_config_fsk, not(k6_no_fsk_rx), any(feature = "fd6818b", k6_orange_fsk))) {24}'
    if new_24 not in table and old_24 in table:
        table = replace_once(table, old_24, new_24, "MOD_API level 24 gate")
    old_fallback = 'cfg!(feature = "fd6818b") { 23 } else { 9 },'
    new_fallback = (
        'cfg!(feature = "fd6818b") { 23 } '
        'else if cfg!(all(k6_orange_fsk, not(k6_no_fsk_rx), feature = "spilib")) { 12 } '
        'else if cfg!(all(k6_orange_fsk, not(k6_no_fsk_rx), k6_orange_fsk_tx)) { 11 } '
        'else if cfg!(all(k6_orange_fsk, not(k6_no_fsk_rx))) { 10 } '
        'else { 9 },'
    )
    if "k6_orange_fsk, not(k6_no_fsk_rx), feature = \"spilib\"" not in table and old_fallback in table:
        table = replace_once(table, old_fallback, new_fallback, "MOD_API Orange fallback level")
    text = text[:a] + table + text[b:]

    path.write_text(text, encoding="utf-8")


def verify_cps(path: Path) -> None:
    text = path.read_text()
    if '#[cfg(all(feature = "spilib", not(k6_no_fsk_rx)))]\n            CMD_CARD_LIST' not in text:
        raise SystemExit("apply-orange-fsk: expected pack-gated CMD_CARD_LIST in src/cps/mod.rs")


def main() -> None:
    patch_build_rs(work / "build.rs")
    patch_fd6818_driver(work / "src/drivers/fd6818.rs")
    patch_pager_rs(work / "src/app/pager.rs")
    verify_cps(work / "src/cps/mod.rs")
    print("Applied opt-in Orange K6 (0x4819) FSK RX + card_store capability gate (TX remains opt-in)")


if __name__ == "__main__":
    main()
