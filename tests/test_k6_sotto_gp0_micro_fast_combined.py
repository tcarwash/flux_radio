"""Source-preserving GP0 RAM-micro + fast4 codec integration and exact RF oracle.

Uses compiled ARM module, virtual microphone DMA, virtual FSK and native
Sotto decoder. Intentionally performs no physical RF, UART, flash, SPI writes.
"""
from pathlib import Path
import hashlib
import numpy as np
import pytest
from sim.k6emu.rf.virtual_link import Channel
from tools.k6_sotto_module import (build, PIN, SOTTO_ARENA_BYTES,
                                    SOTTO_LIVE_SCRATCH_REQUIRED,
                                    SOTTO_SCRATCH_RESERVE,
                                    SOTTO_MODULE_OVERHEAD,
                                    SOTTO_MICRO_SCRATCH_SAVED)
from tools.k6_sotto_virtual_link import prepare,trial,accepted

ROOT=Path(__file__).resolve().parents[1]
OPTS=dict(fast_div=True,fast_history_copy=True,fast_cb_pair=True,fast_lag_pair=True)

@pytest.fixture(scope='module')
def pair(tmp_path_factory):
    t=np.arange(8293)
    pcm=(7000*np.sin(2*np.pi*320*t/8000)+2000*np.sin(2*np.pi*870*t/8000)).astype('<i2')
    d=tmp_path_factory.mktemp('micro-fast4-rf')
    a=prepare(ROOT,d,pcm=pcm,gp0=True)
    # The corrected 20-second capture/drain state machine adds 36B to the
    # non-micro 4-way fast module. It now misses the established 48B scratch
    # safety floor by 36B; reject it rather than weakening the build gate.
    with pytest.raises(ValueError,match='short by 36 bytes'):
        build(host_resources=True,gp0_irq_tx=True,**OPTS)
    code_m,entry_m=build(host_resources=True,gp0_irq_tx=True,ram_micro=True,**OPTS)
    return {'fast4_micro':{**a,'code':code_m,'entry':entry_m}}

def test_pinned_source_untouched_and_module_scratch_margin(pair):
    import subprocess
    assert subprocess.check_output(['git','-C',str(ROOT/'sotto'),'rev-parse','HEAD'],text=True).strip()==PIN
    micro=pair['fast4_micro']['code']
    assert len(micro)==9796
    assert pair['fast4_micro']['entry']==16
    assert hashlib.sha256(micro).hexdigest()=='dc9871a3a3bf37167796f4012a69afe2fff932d2470dd15cad4ec2ea7b853a8e'
    margin=lambda code, micro=False: (SOTTO_ARENA_BYTES-SOTTO_SCRATCH_RESERVE-SOTTO_MODULE_OVERHEAD-
                    len(code)-SOTTO_LIVE_SCRATCH_REQUIRED+(SOTTO_MICRO_SCRATCH_SAVED if micro else 0))
    assert margin(micro,True)==232

def test_micro_fast4_arm_rf_is_codec_exact_and_no_pcm_loss(pair):
    r=trial(pair['fast4_micro'],Channel(),cpi=2.5,adc_cycles=4000,
            spi_us=6.19213,spi_byte_us=.940394,fd_us=60,
            fsk_cooperative_model=True)
    assert accepted(r)
    assert r['samples']==r['samples_expected']==8293
    assert r['codec_exact'] and r['wire_decoder_agrees'] and r['codec_frames']==26
    assert r['session']['complete'] and r['session']['valid']==6 and r['session']['invalid']==0
    assert r['pcm_highwater']<=2 and not r['pcm_lost']
    assert not r['tx']['active'] and not r['lease_expired']

def test_extreme_contention_remains_fail_closed(pair):
    r=trial(pair['fast4_micro'],Channel(),cpi=3.0,adc_cycles=4000,
            spi_us=6.19213,spi_byte_us=.940394,fd_us=60,
            fsk_cooperative_model=True)
    assert not accepted(r)
    assert r['pcm_highwater']==4 and r['pcm_lost']
    assert r['module_return']==-12 and not r['session']['complete']
    assert not r['tx']['active'] and not r['lease_expired']
