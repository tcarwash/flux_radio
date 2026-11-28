"""Guard the virtual IRQ/AFSK stress fixtures against accidental scope drift.

Real test execution is an opt-in Cortex-M0/Unicorn invocation documented
in docs/k6-api27-modem-irq-and-flash-profile-20261128.md.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
from k6_shared_api27_module_scenarios import SOURCES


def test_irq_stimuli_are_bounded_and_contract_checked():
    assert SOURCES["serialstress"] == ("shared_kiss_stress_probe.c", 14, 64)
    assert SOURCES["afskburst"] == ("shared_afsk_burst_probe.c", 13, 0)
    src=(ROOT/"c/k6/mod/shared_kiss_stress_probe.c").read_text()
    assert "#define N 64u" in src
    assert "api->kiss_mode(1)" in src
    assert "api->kiss_mode(0)" in src
    assert "api->tx_on(" not in src
    assert (sum(range(64)) & 0xffff)==0x07e0
    source=(ROOT/"tools/k6_shared_api27_module_scenarios.py").read_text()
    assert 'board.inject_uart_rx(bytes(range(64)))' in source
    assert 'b"\\xc0\\x00\\x40\\xe0\\x07\\xc0"' in source
    assert 'board.uart_irq_handler is None' in source


def test_bell202_burst_and_unkey_are_bounded():
    src=(ROOT/"c/k6/mod/shared_afsk_burst_probe.c").read_text()
    assert "static const uint8_t bits[16]" in src
    assert "api->afsk_tx_send(bits, 128u)" in src
    assert "api->tx_on(1500u)" in src
    assert "api->tx_off()" in src
    assert src.index("api->tx_off()") > src.index("api->afsk_tx_send(")
    assert "api->kiss_mode(" not in src
