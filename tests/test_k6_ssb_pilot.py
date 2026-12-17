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
