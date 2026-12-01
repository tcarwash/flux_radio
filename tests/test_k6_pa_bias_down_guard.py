"""TX-29 protective host register guard and build wiring (no real RF)."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pytest

ROOT=Path(__file__).resolve().parents[1]
POLICY=ROOT/'firmware/k6-aura/pa-bias-down-guard.rs'
PATCHER=ROOT/'firmware/k6-aura/apply-pa-bias-down-guard.py'
BUILDER=ROOT/'firmware/k6-aura/build-fd6818b.sh'


@pytest.mark.skipif(not shutil.which('rustc'),reason='requires host rustc')
def test_rust_pa_bias_guard_only_allows_one_step_under_own_baseline(tmp_path):
    harness=tmp_path/'guard.rs'
    # The SAME source is included in generated target firmware, not a Python
    # reimplementation of the truth table.
    harness.write_text(f'''
#[path="{POLICY}"]
mod policy;
use policy::BiasStep;
#[test]
fn enforces_all_source_guard_factors() {{
    let valid=BiasStep {{
        original:0x1041, observed:0x1041, requested:0x1040,
        driver:0x12a2, tx_state:0xc1fa, tx_live:true,
        lab_owner:true, elapsed_ms:70, rx_hz:446_000_000,
    }};
    assert!(valid.allowed());
    assert!(BiasStep {{requested:0x1041,..valid}}.allowed()); // return to baseline
    assert!(BiasStep {{observed:0x1040,requested:0x1041,..valid}}.allowed());
    assert!(!BiasStep {{requested:0x1042,..valid}}.allowed()); // upward forbidden
    assert!(!BiasStep {{requested:0x104f,..valid}}.allowed());
    assert!(!BiasStep {{requested:0x1140,..valid}}.allowed()); // preserve upper
    assert!(!BiasStep {{observed:0x0040,..valid}}.allowed()); // readback drift
    assert!(!BiasStep {{observed:0x1042,..valid}}.allowed()); // externally raised
    assert!(!BiasStep {{original:0x1042,..valid}}.allowed()); // unknown baseline
    assert!(!BiasStep {{original:0x1040,..valid}}.allowed());
    assert!(!BiasStep {{driver:0x12a3,..valid}}.allowed()); // wrong gain
    assert!(!BiasStep {{driver:0x12e2,..valid}}.allowed()); // reserved bit
    assert!(!BiasStep {{tx_state:0xbff1,..valid}}.allowed()); // RX state
    assert!(!BiasStep {{tx_live:false,..valid}}.allowed());
    assert!(!BiasStep {{lab_owner:false,..valid}}.allowed());
    assert!(!BiasStep {{elapsed_ms:1500,..valid}}.allowed());
    assert!(!BiasStep {{elapsed_ms:u32::MAX,..valid}}.allowed());
    assert!(!BiasStep {{rx_hz:443_500_000,..valid}}.allowed());
}}
''')
    output=tmp_path/'guard'
    cmd=['rustc','--test',str(harness),'-o',str(output)]
    subprocess.run(cmd,check=True,capture_output=True,text=True,timeout=35)
    result=subprocess.run([str(output)],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stdout+result.stderr


def test_build_opt_in_is_preflight_gated_and_default_blocks_direct_pa_writes():
    shell=BUILDER.read_text()
    src=PATCHER.read_text()
    assert 'K6_PA_BIAS_BENCH' in shell
    assert 'K6_LEAN_TXDOG' in shell
    assert 'K6_LIVE_SERIAL' in shell
    assert 'apply-pa-bias-down-guard.py' in shell
    assert '--cfg k6_pa_bias_bench' in shell
    assert 'const MOD_NO_WRITE: [u8; 5] = [0x19, 0x30, 0x33, 0x36, 0x37]' in src
    assert 'app.radio.cw_carrier_off(syst);' in src
    assert 'app.radio.fd6818.reg_write(syst, 0x19, saved)' in src
    assert 'read_volatile(addr_of!(LAST_SLOT)) == 30' in src
    assert 'read_volatile(addr_of!(LIVE_ACTIVE)).is_some()' in src
    assert 'if !req.allowed() { return -1; }' in src


def test_legacy_tx29_probe_not_a_qualified_physical_image():
    src=(ROOT/'c/k6/mod/tx29_openloop_env_probe.c').read_text()
    # Old experimental source requests upward bias beyond 0x1041. Keep it
    # explicitly barred from the protected physical qualification.
    assert '1u, 0u, 2u, 4u, 6u, 8u, 10u, 12u, 14u, 15u, 1u' in src
    assert '#define TX29_RF_ENABLE 0' in src
