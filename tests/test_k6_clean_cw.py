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
