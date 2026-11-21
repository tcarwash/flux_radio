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
