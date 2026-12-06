"""Mailbox v12 is CRC-bound, versioned, and matches the physical raw capture semantics."""
import base64
import math
import struct
from pathlib import Path
import pytest
import numpy as np
from modem import k6mod
from tools.k6_gp0_pga_mailbox import crc16_xmodem,decode_mailbox

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'c/k6/mod/gp0_pga_mailbox.c'

def example_mailbox(hz=1000,amplitude=1.3,noise=1.2,seed=15):
    n=4096; rng=np.random.default_rng(seed)
    x=np.clip(np.rint(32+amplitude*np.sin(2*np.pi*hz*np.arange(n)/92900)
                    +rng.normal(0,noise,n)),0,64).astype('u1')
    raw=bytearray(33);raw[0]=12;raw[1]=12;raw[2]=3
    struct.pack_into('<HH',raw,3,440,4096)
    d=x.astype(np.int32)-32
    struct.pack_into('<iI',raw,7,int(d.sum()),int(np.sum(d*d)))
    raw[15]=x.min();raw[16]=x.max()
    lut=np.asarray([int(round(127*math.sin(2*math.pi*i/64))) for i in range(64)])
    for j,f in enumerate((500,1000,2800)):
        step=round(2**32*f/92900)
        phases=(np.arange(n,dtype=np.uint64)*step)%(2**32)
        idx=(phases>>26).astype(np.int32)
        re=int(np.sum(d*lut[(idx+16)&63]))>>8
        im=int(np.sum(d*lut[idx]))>>8
        struct.pack_into('<hh',raw,17+4*j,re,im)
    struct.pack_into('<H',raw,29,0x4525)
    struct.pack_into('<H',raw,31,crc16_xmodem(raw[:31]))
    return b'\x01'+base64.b64encode(raw)

def test_mailbox_1000hz_and_real_counts():
    r=decode_mailbox(example_mailbox())
    assert r['available'] and r['gp0_groups']==4096
    assert r['raw_mean_counts']==pytest.approx(32,abs=.15)
    assert r['fd6818_reg18_before']=='0x4525'
    assert r['tones']['1000']['amplitude_raw_counts_peak']==pytest.approx(1.3,abs=.15)
    assert r['tones']['500']['amplitude_raw_counts_peak']<.15
    assert r['tones']['2800']['amplitude_raw_counts_peak']<.15

def test_mailbox_2800hz_preserves_upper_voice_band():
    r=decode_mailbox(example_mailbox(2800,0.68,1.25))
    assert r['tones']['2800']['amplitude_raw_counts_peak']==pytest.approx(.68,abs=.14)

def test_invalid_report_rejected():
    raw=example_mailbox()
    assert decode_mailbox(b'\x00')=={'available':False}
    for evil in (raw[:-1],raw[:8]+b'&'+raw[9:],b'\x00'+raw[1:]):
        with pytest.raises(ValueError):decode_mailbox(evil)
    packet=bytearray(base64.b64decode(raw[1:]))
    for offset,value in ((0,11),(1,9),(2,0),(6,0),(30,0x65)):
        modified=packet.copy();modified[offset]=value
        struct.pack_into('<H',modified,31,crc16_xmodem(modified[:31]))
        with pytest.raises(ValueError):
            decode_mailbox(b'\x01'+base64.b64encode(modified))

def test_mailbox_module_compiles_and_restores_exact_pga():
    s=SRC.read_text()
    binary,entry=k6mod.build(str(SRC))
    assert k6mod.module_name(binary)=='GP0 PGA MTR'
    assert entry==k6mod.bin_entry(binary)
    assert len(binary)<2400
    assert 12800-1040-24-len(binary)-(644+4096)>4000
    assert 'fsk_async' not in s
    assert 'a->say("MAB1:CLR")' in s
    assert 'mic_stream(11,0,0)!=0x4750' in s
    assert 'mic_stream(7,0,GPMAIL_PGA)' in s
    assert 'mic_stream(9,ring,GPMAIL_SAMPLES)' in s
    assert 'if(gain_after!=gain_before)' in s
    assert s.index('a->tx_off()')<s.index('save_result(a,report)')
    assert 'GPMAIL_HZ 446000000u' in s
