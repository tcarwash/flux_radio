"""Host-only tests exercise exactly the C code compiled into the ARM GP0 module."""
from __future__ import annotations
import ctypes
import subprocess
from pathlib import Path
import numpy as np
import pytest
from tools.k6_sotto_module import build

ROOT=Path(__file__).resolve().parents[1]
HEADER=ROOT/'c/k6/mod/sotto_gp0_agc.h'
MODULE=ROOT/'c/k6/mod/sotto_gp0_irq_tx.c'

@pytest.fixture(scope='module')
def runner(tmp_path_factory):
    path=tmp_path_factory.mktemp('agc_c')/'libgp0agc.so'
    source='''#include "sotto_gp0_agc.h"
void bench_init(gp0_agc_t *s){ gp0_agc_init(s); }
void bench_block(gp0_agc_t *s,int16_t *samples){gp0_agc_block(s,samples);}
'''
    subprocess.run(['gcc','-O2','-std=c11','-Wall','-Wextra','-Werror','-fPIC',
                    '-shared','-x','c','-I'+str(HEADER.parent),'-','-o',str(path)],
                    input=source.encode(),capture_output=True,check=True,timeout=15)
    lib=ctypes.CDLL(str(path))
    p=ctypes.POINTER(ctypes.c_uint16)
    lib.bench_init.argtypes=[p]
    lib.bench_block.argtypes=[p,ctypes.POINTER(ctypes.c_int16)]
    def run(samples):
        data=np.asarray(samples,dtype='<i2')
        assert len(data)%80==0
        state=ctypes.c_uint16()
        lib.bench_init(ctypes.byref(state))
        out=data.copy(); gain=[]
        for j in range(0,len(out),80):
            b=out[j:j+80]
            lib.bench_block(ctypes.byref(state),b.ctypes.data_as(ctypes.POINTER(ctypes.c_int16)))
            gain.append(int(state.value))
        return out,np.asarray(gain)
    return run

def test_no_silence_amplification_even_on_long_blocks(runner):
    x=np.zeros(8000,dtype=np.int16)
    y,g=runner(x)
    assert not y.any()
    assert np.all(g==256)
    # Low background under the quiet threshold never gets amplified.
    noise=np.resize(np.array([-900,900],dtype=np.int16),8000)
    y,g=runner(noise)
    assert np.array_equal(y,noise) and np.all(g==256)

def test_instant_limiter_and_per_block_state(runner):
    data=np.tile(np.round(4200*np.sin(2*np.pi*1000*np.arange(80)/8000)),90).astype('<i2')
    y,g=runner(data)
    assert g[0]>256 and g[-1]>g[0] and g[-1]<=1024
    assert np.max(np.abs(y))<=18000
    # Loud pulse with mean energy BELOW the gate still gets peak-limited.
    impulse=np.zeros(80,dtype='<i2');impulse[4]=32000
    burst=np.concatenate([data,impulse])
    z,levels=runner(burst)
    assert 10000 < z[-76] <=18000
    assert levels[-1] < levels[-2]
    assert np.max(np.abs(z))<=18000

def test_quiet_decay_fades_previous_gain_not_hiss_surges(runner):
    voice=np.tile(np.round(4000*np.sin(2*np.pi*1000*np.arange(80)/8000)),70).astype('<i2')
    hiss=np.resize(np.array([-600,600],dtype='<i2'),1600)
    x=np.concatenate([voice,hiss])
    y,levels=runner(x)
    assert levels[69]>400
    assert levels[-1]==256
    assert levels[70] <=levels[69]
    assert np.max(abs(y[-80:].astype(int))) <=600

def test_frequencies_preserved_after_gain_settles(runner):
    for hz in [500,1000,2800]:
        t=np.arange(8000)
        x=np.round(4200*np.sin(2*np.pi*hz*t/8000)).astype('<i2')
        y,_=runner(x)
        before=x[-4000:].astype(float)
        after=y[-4000:].astype(float)
        # A block-only amplitude controller cannot generate clipping or
        # significantly distort a steady upper-voice sinusoid at equilibrium.
        scale=float(np.dot(before,after)/np.dot(before,before))
        residual=after-before*scale
        assert scale>1.0
        assert np.std(residual)/np.std(after)<0.025
        assert np.max(np.abs(after))<=18000

def test_opting_in_does_not_mutate_standard_sotto_build():
    a,_=build(host_resources=True,gp0_irq_tx=True)
    b,_=build(host_resources=True,gp0_irq_tx=True,gp0_agc=False)
    assert a==b and len(a)==9820  # 20s capture cutoff changed binary
    with pytest.raises(ValueError,match='AGC'):
        build(host_resources=True,live_tx=True,gp0_agc=True)
    with pytest.raises(ValueError,match='AGC'):
        build(host_resources=True,gp0_wiener_fir_tx=True,gp0_agc=True)

def test_pga12_agc_combination_is_blocked_until_24_extra_bytes_reclaimed():
    # The bounded 20s drain consumes 36B more than the old module. Preserve
    # the 48B gate: even optimized AGC+PGA12 must not ship until it fits.
    for opts,short in (({},76),({'fast_history_copy':True},36),
                       ({'fast_history_copy':True,'fast_div':True},24)):
        with pytest.raises(ValueError,match=f'short by {short} bytes'):
            build(host_resources=True,gp0_irq_tx=True,gp0_pga_code=12,
                  ram_micro=True,gp0_agc=True,**opts)
    # Opt-in AGC without PGA12 remains a separate functional research path.
    code,_=build(host_resources=True,gp0_irq_tx=True,ram_micro=True,
                 fast_history_copy=True,fast_div=True,gp0_agc=True)
    assert 14976-1040-24-len(code)-(4080-196)>=48
    src=MODULE.read_text()
    assert src.index('gp0_agc_block(&c->agc')<src.index('slim_encode10(c->enc,p,f)')
    assert 'gp0_agc_block' not in (ROOT/'c/k6/mod/sotto_live_engine.h').read_text()


def test_random_fullscale_int16_blocks_never_wrap_or_clip(runner):
    rng=np.random.default_rng(2991)
    x=rng.integers(-32768,32768,size=80*150,dtype=np.int16)
    # Distinct minimum representable negative sample is safe to handle.
    x[29]=-32768
    y,g=runner(x)
    assert not np.any((y>=32767)|(y<=-32768))
    assert g.min()>=128 and g.max()<=1024
    assert np.max(np.abs(y.astype(np.int32)))<=18000
