"""Host-only instruction tests. Mock TX state, not a physical RF qualification."""
from pathlib import Path
from test_k6_i2s import run, need_clang, rssi_reg
ROOT=Path(__file__).resolve().parents[1]
PILOT=str(ROOT/'c/k6/mod/ssb_r40_pilot.c')
CENSUS=str(ROOT/'c/k6/mod/ssb_rx_census.c')
BASE={0:0x4829,7:0,8:0,0x19:0x1041,0x30:0xbff1,0x36:0x22,0x37:0x9f1f,0x40:0x3516,0x51:0x9037,0x67:rssi_reg(-117),0x72:0x3065}
def pilot(tx,**kwargs):
    regs=dict(BASE)
    regs[0x30]=lambda _: 0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    return run(regs,src=PILOT,level=3,tx=tx,write_us=120,**{'rx_hz':446000000,**kwargs})
@need_clang
def test_census_no_writes():
    ret,said,regs,writes=run(dict(BASE),src=CENSUS,level=2)
    assert ret==42 and 'R00=4829' in said and 'R51=9037' in said and not writes
@need_clang
def test_pilot_pa_off_and_downward_only():
    tx={};ret,said,regs,writes=pilot(tx)
    assert ret==40,(ret,said)
    assert [n for n,*_ in tx['log']]==['tx_on','tx_pa','tx_pa','tx_off']
    assert all(v==0 for n,v,_ in tx['log'] if n=='tx_pa')
    assert tx['log'][0][1]==650
    assert set(r for r,v in writes)<={7,8,0x40,0x51}
    assert [v for r,v in writes if r==0x40]==[0x3515,0x3516,0x3516]
    assert regs[0x40]==BASE[0x40] and regs[0x51]==BASE[0x51] and regs[7]==BASE[7]
@need_clang
def test_wrong_frequency_refuses():
    tx={};ret,*_=pilot(tx,rx_hz=146520000)
    assert ret==-1 and not tx.get('log')
@need_clang
def test_tx_refusal_no_writes():
    tx={'on_ret':-1};ret,*_=pilot(tx)
    assert ret==-3 and not tx.get('w')
@need_clang
def test_key_abort_restores():
    tx={};ret,_,regs,_=pilot(tx,keys=((90000,100000),))
    assert ret!=40 and regs[0x40]==BASE[0x40] and regs[0x51]==BASE[0x51]
    assert tx['log'][-1][0]=='tx_off'

BUS=str(ROOT/'c/k6/mod/ssb_fsk_bus.c')
FSK_CENSUS=str(ROOT/'c/k6/mod/ssb_fsk_census.c')
@need_clang
def test_fsk_census_no_writes():
    ret,said,regs,writes=run(dict(BASE),src=FSK_CENSUS,level=2)
    assert ret==70 and not writes and any('256 reads' in l for l in said)
@need_clang
def test_fsk_bus_only_noop_writes():
    ret,said,regs,writes=run(dict(BASE),src=BUS,level=2,write_us=120)
    assert ret==71 and writes==[(0x70,0)]*256
    assert any('256 no-op writes' in l for l in said)
@need_clang
def test_fsk_bus_refuses_active_modulator():
    for reg in (0x58,0x59,0x70):
        ret,_,_,writes=run({**BASE,reg:1},src=BUS,level=2)
        assert ret==-1 and not writes

REF=str(ROOT/'c/k6/mod/ssb_carrier_ref.c')
@need_clang
def test_reference_no_register_mutations():
    tx={};regs=dict(BASE)
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    ret,_,_,writes=run(regs,src=REF,level=3,tx=tx,rx_hz=446000000)
    assert ret==72 and not writes and [n for n,*_ in tx['log']]==['tx_on','tx_off']

HOLD=str(ROOT/'c/k6/mod/ssb_fsk_hold_pilot.c')
FSK_BASE={**BASE,0x3f:0x0800,0x58:0,0x59:0,0x5a:0x85cf,0x5b:0xab45,0x5c:0x5665,0x5d:0x0f00,0x70:0}
def held(tx,extra=None,**kw):
    regs={**FSK_BASE,**(extra or {})}
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    return run(regs,src=HOLD,level=3,tx=tx,write_us=120,**{'rx_hz':446000000,**kw})
@need_clang
def test_held_fsk_gain_steps_and_restore():
    tx={};ret,said,regs,writes=held(tx)
    assert ret==73,(ret,said,tx)
    assert [v for r,v in writes if r==0x70]==[0x80,0x90,0x95,0x90,0x80,0]
    assert [v for r,v in writes if r==0x5f]==[0xffff]*33
    assert not any(r in (0x08,0x19,0x30,0x33,0x36,0x37) for r,v in writes)
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert regs[r]==FSK_BASE[r]
    assert [n for n,*_ in tx['log']]==['tx_on','tx_pa','tx_pa','tx_pa','tx_off']
    assert tx['log'][0][1]==650
@need_clang
def test_held_fsk_busy_refuses():
    for r in (0x58,0x59,0x70):
        tx={};ret,_,_,writes=held(tx,{r:1})
        assert ret==-1 and not writes and not tx.get('log')
@need_clang
def test_held_fsk_key_abort_restores():
    tx={};ret,_,regs,writes=held(tx,keys=((200000,230000),))
    assert ret!=73 and tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert regs[r]==FSK_BASE[r]
@need_clang
def test_held_fsk_stale_irq_aborts():
    tx={};ret,_,regs,writes=held(tx,{0x0c:1})
    assert ret!=73 and not any(n=='tx_pa' and v==1 for n,v,_ in tx['log'])
    assert regs[0x59]==0 and regs[0x70]==0

LADDER=str(ROOT/'c/k6/mod/ssb_fsk_ladder.c')
@need_clang
def test_ladder_bounds_and_restoration():
    tx={};regs=dict(FSK_BASE)
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    ret,said,after,writes=run(regs,src=LADDER,level=3,tx=tx,write_us=120,rx_hz=446000000)
    assert ret==74,(ret,said)
    assert [v for r,v in writes if r==0x70]==[0x80,0x80,0x88,0x90,0x95,0xa0,0xb0,0xc0,0xe0,0x90,0x80,0]
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]

TIMING=str(ROOT/'c/k6/mod/ssb_fsk_step_timing.c')
@need_clang
def test_step_timing_bounded():
    tx={};regs=dict(FSK_BASE)
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    ret,said,after,writes=run(regs,src=TIMING,level=3,tx=tx,write_us=120,rx_hz=446000000)
    assert ret==75,(ret,said)
    gains=[v for r,v in writes if r==0x70]
    assert gains.count(0xb0)==60 and set(gains)<={0,0x80,0xa0,0xb0}
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]

TONE=str(ROOT/'c/k6/mod/ssb_fsk_phase_tone.c')
@need_clang
def test_phase_tone_deadlines():
    tx={};regs=dict(FSK_BASE)
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    ret,said,after,writes=run(regs,src=TONE,level=3,tx=tx,write_us=120,rx_hz=446000000,ticks_us=5)
    assert ret==76,(ret,said)
    steps=[(v,us) for r,v,us in tx['w'] if r==0x70][2:-1]
    assert len(steps)==200 and len({v for v,us in steps})>1
    assert abs((steps[-1][1]-steps[0][1])-199*500)<150
    assert max(b[1]-a[1] for a,b in zip(steps,steps[1:]))<650
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]
@need_clang
def test_phase_tone_overrun_dekeys():
    tx={};regs=dict(FSK_BASE)
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    ret,said,after,writes=run(regs,src=TONE,level=3,tx=tx,write_us=800,rx_hz=446000000,ticks_us=5)
    assert ret==-8,(ret,said)
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]

TWO=str(ROOT/'c/k6/mod/ssb_fsk_twotone.c')
@need_clang
def test_two_tone_deadlines_and_restore():
    tx={};regs=dict(FSK_BASE)
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    ret,said,after,writes=run(regs,src=TWO,level=3,tx=tx,write_us=120,rx_hz=446000000,ticks_us=5)
    assert ret==77,(ret,said)
    steps=[(v,us) for r,v,us in tx['w'] if r==0x70][2:-1]
    assert len(steps)==200 and len({v for v,us in steps})>=3
    assert all(0x80<=v<=0xe0 for v,us in steps)
    assert abs((steps[-1][1]-steps[0][1])-199*500)<150
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]

TWO_OFF=str(ROOT/'c/k6/mod/ssb_fsk_twotone_paoff.c')
@need_clang
def test_two_tone_paoff_deadlines_and_restore():
    tx={};regs=dict(FSK_BASE)
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    ret,said,after,writes=run(regs,src=TWO_OFF,level=3,tx=tx,write_us=120,rx_hz=446000000,ticks_us=5)
    assert ret==80,(ret,said)
    steps=[(v,us) for r,v,us in tx['w'] if r==0x70][2:-1]
    assert len(steps)==200 and abs((steps[-1][1]-steps[0][1])-199*500)<150
    assert max(b[1]-a[1] for a,b in zip(steps,steps[1:]))<650
    assert not any(n=='tx_pa' and v!=0 for n,v,_ in tx['log'])
    assert not any(r in (0x08,0x19,0x30,0x33,0x36,0x37) for r,v in writes)
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]
@need_clang
def test_two_tone_paoff_overrun_dekeys():
    tx={};regs=dict(FSK_BASE)
    regs[0x30]=lambda _:0xc1fa if any(n=='tx_on' for n,*_ in tx.get('log',[])) and not any(n=='tx_off' for n,*_ in tx.get('log',[])) else 0xbff1
    ret,said,after,writes=run(regs,src=TWO_OFF,level=3,tx=tx,write_us=800,rx_hz=446000000,ticks_us=5)
    assert ret==-8,(ret,said)
    assert tx['log'][-1][0]=='tx_off'
    for r in (0x3f,0x58,0x59,0x5a,0x5b,0x5c,0x5d,0x70,0x72):assert after[r]==FSK_BASE[r]
