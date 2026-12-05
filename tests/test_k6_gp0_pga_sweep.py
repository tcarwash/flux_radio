"""Default-off, nonflashing contract for experimental FD6818B GP0 PGA probe.

These are source/guard tests, not proof of B-chip analog gain or GP0 fidelity.
Physical qualification requires a separate API30 host and controlled input.
"""
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
MIC=(ROOT/"firmware/k6-aura/sotto-api30-mic.rs.inc").read_text()
BUILD=(ROOT/"firmware/k6-aura/build-fd6818b.sh").read_text()
RX=(ROOT/"c/k6/mod/gp0_gain_rx_regs.c").read_text()


def test_pga_is_opt_in_and_only_for_explicit_gp0_route():
    assert 'K6_SOTTO_GP0_PGA_SWEEP:-0' in BUILD
    assert 'PACK_CFG="$PACK_CFG --cfg k6_sotto_gp0_pga_sweep"' in BUILD
    assert 'K6_SOTTO_GP0_PGA_SWEEP must be 0 or 1' in BUILD
    assert 'k6_sotto_gp0_fast_isr' in BUILD.lower() or "K6_SOTTO_GP0_FAST_ISR" in BUILD
    assert '#[cfg(k6_sotto_gp0_pga_sweep)]\n    if route_only && !matches!(n,0|8|9|10|11|12){return -1;}' in MIC
    assert 'if route_only && n!=0 {' in MIC
    assert 'if op==11{return 0x4750;}' in MIC
    assert 'a->mic_stream(11,0,0)!=0x4750' in (ROOT/"c/k6/mod/gp0_popcount_air_tx.c").read_text()
    assert 'fd.reg_write(syst,0x18,desired);' in MIC
    assert 'let desired=(before&0x07ff)|((n as u16)<<11);' in MIC


def test_exact_pga_restore_happens_before_mic_route_teardown():
    assert MIC.index('SOTTO_GP0_PGA_SAVED=before;') < MIC.index('SOTTO_GP0_PGA_ACTIVE=true;')
    assert MIC.index('SOTTO_GP0_PGA_ACTIVE=true;') < MIC.index('fd.reg_write(syst,0x18,desired);')
    assert MIC.index('if fd.reg_read(syst,0x18)!=desired {') < MIC.index('sotto_mic_stop();return -4;')
    assert MIC.index('app.radio.fd6818.reg_write(syst,0x18,SOTTO_GP0_PGA_SAVED);') < MIC.index('for i in 0..4 {app.radio.fd6818.reg_write(syst,SOTTO_MIC_REGS')
    assert 'SOTTO_GP0_PGA_ACTIVE=false;' in MIC
    assert 'if !SOTTO_MIC_ROUTE{return;}' in MIC
    assert '#[cfg(all(k6_sotto_mic,k6_sotto_gp0_pga_sweep))]' in MIC
    assert 'SOTTO_MIC_REGS:[u8;4]=[0x30,0x47,0x48,0x7d];' in MIC


def test_gain_register_mask_preserves_other_bits_and_bounds_selection():
    saved=0x4525
    for code in (8,9,10,11,12):
        modified=(saved & 0x07ff)|(code<<11)
        assert (modified & 0x07ff)==(saved & 0x07ff)
        assert (modified >> 11)==code
    assert (saved & 0xF800)>>11 == 8
    assert 'n,0|8|9|10|11|12' in MIC
    assert '0x18' in RX


def test_rx_hardware_snapshot_is_strictly_read_only():
    for forbidden in ('->fd_write(', '->tx_on(', '->tx_off(', '->tx_pa(',
                      '->tune(', 'spi_write', 'erase_flash'):
        assert forbidden not in RX
    assert '443500000u' in RX
    assert 'api->key_down()' in RX
    assert 'api->fd_read(0x18)' in RX
    assert 'api->fd_read(0x7d)' in RX
    assert '#define K6_MODULE_LEVEL 2' in RX
