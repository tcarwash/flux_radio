"""Verify the firmware's bounded CW Morse tree."""
import re
from pathlib import Path


def test_morse_tree():
    s = (Path(__file__).resolve().parents[1]/"firmware/k6-aura/apply-clean-cw.py").read_text()
    tree = re.search(r'const MORSE: &\[u8\] = b"([^"]+)";', s)[1]
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+/="
    codes = [".-", "-...", "-.-.", "-..", ".", "..-.", "--.", "....", "..", ".---", "-.-", ".-..", "--", "-.", "---", ".--.", "--.-", ".-.", "...", "-", "..-", "...-", ".--", "-..-", "-.--", "--..", "-----", ".----", "..---", "...--", "....-", ".....", "-....", "--...", "---..", "----.", ".-.-.", "-..-.", "-...-"]
    assert len(tree)==64
    assert sorted(c for c in tree if c!="~")==sorted(letters)
    for letter, code in zip(letters, codes):
        assert bin(tree.index(letter))[3:].replace("0",".").replace("1","-")==code


def test_clean_cw_keyup_hard_rf_cut_overlay():
    """Release must drop the RFIC out of TX rather than await break-in hang."""
    s = (Path(__file__).resolve().parents[1]/"firmware/k6-aura/apply-cw-local-tone.py").read_text()
    assert "IMMEDIATE_CW_KEYUP_RF_CUTOFF" in s
    body = s.split("IMMEDIATE_CW_KEYUP_RF_CUTOFF:", 1)[1]
    assert body.index("if !down && app.cw_tx_active") < body.index("if app.mode != Mode::Standby")
    assert body.index("app.radio.cw_carrier_off(syst)") < body.index("app.radio.enter_rx(syst)")
    assert "app.cw_tx_active = false;" in body
    assert "app.cw_hang_ticks = 0;" in body
    assert "app.cw_key_down = false;" in body


def test_low_power_cw_fall_shape_gate_and_hard_rx():
    """Experimental key-up ramp is bounded to Low @ 146.560MHz; RX always wins."""
    s=(Path(__file__).resolve().parents[1]/'firmware/k6-aura/apply-cw-local-tone.py').read_text()
    assert 'LOW_ONLY_CW_FALL_SHAPING' in s
    assert 'self.cfg.modulation != Modulation::Cw' in s
    assert 'self.cfg.power != Power::Low' in s
    assert 'self.cfg.tx_freq_hz != 146_560_000' in s
    assert 'for fifths in [4u16, 3, 2, 1]' in s
    assert 'crate::hal::delay::us(syst, 1000)' in s
    assert 'if board::power_switch_off(self.gpioa) { break; }' in s
    assert 'self.fd6818.pa_off(syst);' in s
    # The high-priority key-up RX transition is mandatory even after shaping.
    release=s.split('IMMEDIATE_CW_KEYUP_RF_CUTOFF: do not rely',1)[1]
    release=release.split('if app.mode != Mode::Standby',1)[0]
    assert 'app.radio.enter_rx(syst)' in release
    # Overlay 2 patches in the shaping call after creating the protected release.
    assert "app.radio.cw_carrier_off_shaped_low(syst);" in s.split('LOW_ONLY_CW_FALL_SHAPING',1)[1]
    assert 'app.radio.cw_carrier_off(syst);' in s.split('LOW_ONLY_CW_FALL_SHAPING',1)[1]
    assert 'app.cw_hang_ticks = 0;' in release
    assert 'app.cw_tx_active = false;' in release
