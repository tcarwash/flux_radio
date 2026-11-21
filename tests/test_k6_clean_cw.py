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


def test_manual_cw_stepped_envelope_preserves_hard_rx_cutdown():
    """Shaping must be bounded and always followed by RFIC RX, not BK-IN hang."""
    src = (Path(__file__).resolve().parents[1]/'firmware/k6-aura/apply-cw-local-tone.py').read_text()
    assert 'MANUAL_CW_RF_ENVELOPE' in src
    assert 'for step in [1u16, 2, 3, 4, 5]' in src
    assert 'for step in [4u16, 3, 2, 1]' in src
    assert 'power_switch_off(self.gpioa)' in src
    assert '!self.ptt_asserted()' in src
    assert 'if !app.radio.cw_carrier_ramp_on(syst)' in src
    assert 'app.radio.cw_carrier_ramp_off(syst);' in src
    release=src.split('IMMEDIATE_CW_KEYUP_RF_CUTOFF: do not rely',1)[1]
    assert 'app.radio.enter_rx(syst)' in release.split('if app.mode != Mode::Standby',1)[0]
    assert 'app.cw_hang_ticks = 0;' in release.split('if app.mode != Mode::Standby',1)[0]
