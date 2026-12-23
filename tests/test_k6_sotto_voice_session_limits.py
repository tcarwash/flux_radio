"""Safety guards for Sotto's 20s voice capture plus 25s TX lease."""
from pathlib import Path
import re
SOURCE=Path(__file__).resolve().parents[1]/'c/k6/mod/sotto_gp0_irq_tx.c'

def test_20s_capture_has_separate_bounded_drain_and_hard_lease():
    s=SOURCE.read_text()
    assert '#define SOTTO_GP0_CAPTURE_LIMIT_MS 20000u' in s
    assert '#define SOTTO_GP0_DRAIN_LIMIT_MS 23500u' in s
    assert 'a->tx_on(25000u)' in s
    assert '#define SOTTO_SETTLE_US 800000u' in s  # MICIN bias stabilization retained for non-gate GP0
    assert 'a->delay_us(SOTTO_SETTLE_US);' in s
    assert 'while((elapsed=a->ms()-t0)<SOTTO_GP0_DRAIN_LIMIT_MS)' in s
    assert '(!r||elapsed>=SOTTO_TALK_MS)' in s
    assert 'if(sl_engine_release(s,&o,&c))FAIL("GP0 OTHER",0);' in s
    assert 'if(r==1)return (int)s->tx.encoded;' in s
    assert 'FAIL("GP0 DRAIN TIMEOUT",0);' in s
    assert 'stop(&c);end(&c);' in s
    assert 'while(a->ms()-t0<20000u)' not in s

def test_drain_never_expands_watchdog_lease():
    s=SOURCE.read_text()
    capture=int(re.search(r'#define SOTTO_GP0_CAPTURE_LIMIT_MS (\d+)u',s).group(1))
    drain=int(re.search(r'#define SOTTO_GP0_DRAIN_LIMIT_MS (\d+)u',s).group(1))
    assert capture==20000
    assert 22000<=drain<=23900
    assert drain+800<=25000-200  # leave >=200ms host lease margin


def test_real_arm_20s_harness_rejects_premature_fake_auto_capture():
    from tools.k6_sotto_voice_module_smoke_arm_gate import run
    import inspect
    src=inspect.getsource(run)
    assert "source_halves-128<=half<=source_halves" in src
    assert "half*8/input_group_rate>=19.98" in src
    assert "and not released" in src
    assert "and not auto_cap:" in src
    assert "groups[:half*8]" in src
    assert "auto_cap_holding_virtual_ptt=auto_cap" in src


def test_long_reference_supports_full_20s_without_expanding_radio_memory():
    from tools.k6_sotto_voice_module_smoke_arm_gate import run
    import inspect
    src=inspect.getsource(run)
    assert 'if not 80<=len(pcm)<=200000:' in src
    assert 'scratch_bytes=16384 if source_halves>32768 else 4096' in src
    assert 'len(pcm)//80' in src
