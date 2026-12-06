"""Virtual RF/codec qualification of compiled PGA12+AGC K6 module.

No physical radio I/O. The mock supports only the exact PGA12 handshake and
restores the synthetic REG18 after capture. PCM is supplied externally;
this does not model the physical analog PGA transfer function.
"""
from __future__ import annotations
import ctypes
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pytest
from tools.k6_sotto_module import build
from tools.k6_sotto_gp0_agc_replay import compile_agc,agc
import tools.k6_sotto_virtual_link as virtual
from sim.k6emu.rf.virtual_link import Channel

ROOT=Path(__file__).resolve().parents[1]

class GP0Pga12Host(virtual.LiveTx):
    instances=[]
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.pga_reg_before=0x4525
        self.fd_regs[0x18]=self.pga_reg_before
        self.pga_capability_reads=0
        self.pga_armed=False
        self.pga_restored=False
        self.instances.append(self)
    def on_stub(self,uc,addr,size,data):
        name=self.names[(addr-self.stubs)//16]
        op=uc.reg_read(self.A.UC_ARM_REG_R0) if name=='mic_stream' else -1
        code=uc.reg_read(self.A.UC_ARM_REG_R2) if name=='mic_stream' else 0
        if name=='mic_stream' and op==11:
            self.pga_capability_reads+=1
            ret=0x4750 if self.keyed and self.gp0 and not self.gp0_route else -1
            self.tick(96)
            uc.reg_write(self.A.UC_ARM_REG_R0,ret&0xffffffff)
            return
        super().on_stub(uc,addr,size,data)
        if name=='mic_stream' and op==7 and code==12 and self.gp0_route:
            self.fd_regs[0x18]=(self.pga_reg_before&0x07ff)|(12<<11)
            self.pga_armed=True
        elif name=='mic_stream' and op==1 and self.pga_armed:
            self.fd_regs[0x18]=self.pga_reg_before
            self.pga_restored=True

@pytest.fixture(scope='module')
def bench(tmp_path_factory):
    d=tmp_path_factory.mktemp('sotto-agc-virtual')
    t=np.arange(8320)
    # One second of repeatable 320+870Hz speech-like, but not human voice.
    pcm=np.round(5400*np.sin(2*np.pi*320*t/8000)+
                 1800*np.sin(2*np.pi*870*t/8000)).clip(-32768,32767).astype('<i2')
    lib=compile_agc(d)
    unmodified,processed,_=agc(lib,pcm)
    assert not np.array_equal(unmodified,processed)
    # Native codec oracle must receive *AGC-processed* samples; the emulator
    # GP0 DMA must still receive the original microphone samples.
    data=virtual.prepare(ROOT,d,pcm=processed,gp0=True)
    data['pcm']=unmodified
    module,entry=build(host_resources=True,gp0_irq_tx=True,ram_micro=True,
                       fast_history_copy=True,fast_div=True,gp0_pga_code=12,
                       gp0_agc=True)
    return {**data,'code':module,'entry':entry}

def test_combined_agc_pga12_encodes_byte_exact_and_dekeys(bench):
    GP0Pga12Host.instances.clear()
    with patch.object(virtual,'LiveTx',GP0Pga12Host):
        result=virtual.trial(bench,Channel(),cpi=2.5,adc_cycles=4000,
                             spi_us=6.1921296,spi_byte_us=.9403935,fd_us=60)
    assert virtual.accepted(result),result
    assert result['codec_exact'] and result['wire_decoder_agrees']
    assert result['session']['complete']
    assert result['samples']==result['samples_expected']==8320
    assert not result['pcm_lost'] and result['pcm_highwater']<=2
    assert not result['tx']['active'] and not result['lease_expired']
    instance=GP0Pga12Host.instances[-1]
    assert instance.pga_capability_reads==1
    assert instance.pga_armed and instance.pga_restored
    assert instance.fd_regs[0x18]==instance.pga_reg_before


def test_missing_pga_capability_fails_closed_without_rf(bench):
    # Unpatched API29/31 mock rejects mic_stream(op11): installed non-PGA
    # firmware must never silently encode voice with a different gain.
    result=virtual.trial(bench,Channel(),cpi=1.5,adc_cycles=1000,
                         spi_us=6.1921296,spi_byte_us=.9403935,fd_us=60)
    assert not virtual.accepted(result)
    assert result['module_return']==-12
    assert not result['tx']['active'] and not result['lease_expired']
    assert not result['session']['complete']
