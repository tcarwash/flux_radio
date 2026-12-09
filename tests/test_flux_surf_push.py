"""Native tests of the *same* K6 and UV-21 SURF candidate/confirmation policy.

No Python replica: a native shared library executes c/common/flux_surf_peaks.h.
Receive/tune timing stays with each backend, so these cover policy only.
SPDX-License-Identifier: MIT
"""
import ctypes as C
import subprocess
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
class Peak(C.Structure):
    _fields_=[('f',C.c_uint32),('w',C.c_uint16),('h',C.c_uint8),('bad',C.c_uint8)]
class Offer(C.Structure):
    _fields_=[('slot',C.c_uint16),('needs_read',C.c_uint8),('committed',C.c_uint8)]

@pytest.fixture(scope='module')
def policy(tmp_path_factory):
    out=tmp_path_factory.mktemp('surf-push')/'policy.so'
    source=r'''
#include "c/common/flux_surf_peaks.h"
flux_surf_offer_t push(flux_surf_peak_t *p, unsigned n, uint32_t hz,
    uint16_t width, uint32_t step, uint8_t settled, int floor,
    unsigned retry, int can_read) {
  return flux_surf_peak_offer(p,n,hz,width,step,settled,floor,retry,can_read);
}
void finish(flux_surf_peak_t *p,unsigned n,unsigned slot,uint32_t hz,
    uint16_t width,int dbm,int floor,unsigned retry) {
  flux_surf_peak_finish(p,n,slot,hz,width,dbm,floor,retry);
}
int rising(int quick,int old,int floor,int full,int budget,int moved,int good) {
  return flux_surf_peak_confirm_rise(quick,old,floor,full,budget,moved,good);
}
typedef struct {uint32_t lo; uint32_t step;} raster_data_t;
uint32_t round_native(void *ctx,uint32_t hz) {
  raster_data_t *r=(raster_data_t *)ctx;
  return r->lo + ((hz-r->lo + r->step/2u)/r->step)*r->step;
}
uint32_t align_channel(flux_surf_peak_t *p,unsigned n,
    uint32_t f,uint32_t step,uint32_t lo) {
  raster_data_t r={lo,step};
  return flux_surf_peak_align_raster(p,n,f,step,round_native,&r);
}
int jump(const flux_surf_peak_t *p,unsigned n,uint32_t center,uint32_t lo,
    uint32_t hi,uint32_t step,int direction,unsigned *slot,uint32_t *hz) {
  raster_data_t r={lo,step};
  return flux_surf_peak_select(p,n,center,lo,hi,round_native,&r,direction,slot,hz);
}
unsigned peak_size(void) {return sizeof(flux_surf_peak_t);}
'''
    subprocess.run(['cc','-std=c99','-O2','-Wall','-Wextra','-Werror',
      '-shared','-fPIC','-I',str(ROOT),'-xc','-','-o',str(out)],
      input=source,text=True,check=True)
    lib=C.CDLL(str(out));pp=C.POINTER(Peak)
    lib.push.argtypes=[pp,C.c_uint,C.c_uint32,C.c_uint16,C.c_uint32,
                       C.c_uint8,C.c_int,C.c_uint,C.c_int]
    lib.push.restype=Offer
    lib.finish.argtypes=[pp,C.c_uint,C.c_uint,C.c_uint32,C.c_uint16,
                         C.c_int,C.c_int,C.c_uint]
    lib.rising.argtypes=[C.c_int]*7;lib.rising.restype=C.c_int
    lib.jump.argtypes=[pp,C.c_uint,C.c_uint32,C.c_uint32,C.c_uint32,
                       C.c_uint32,C.c_int,C.POINTER(C.c_uint),C.POINTER(C.c_uint32)]
    lib.jump.restype=C.c_int
    lib.align_channel.argtypes=[pp,C.c_uint,C.c_uint32,C.c_uint32,C.c_uint32]
    lib.align_channel.restype=C.c_uint32
    lib.peak_size.restype=C.c_uint
    return lib

def test_no_new_module_abi_or_buffer(policy):
    assert C.sizeof(Peak)==policy.peak_size()==8
    assert C.sizeof(Offer)==4

def test_staged_settled_request_then_real_confirmation(policy):
    peaks=(Peak*2)()
    r=policy.push(peaks,2,440_625_000,40,25_000,0,-125,6,1)
    assert (r.slot,r.needs_read,r.committed)==(0,1,0)
    assert peaks[0].h==0
    policy.finish(peaks,2,r.slot,440_625_000,40,-78,-125,6)
    # A newly *confirmed* peak has two independent observations:
    # quick spectrum + settled RF; 16px initially, 8px on revisits.
    assert (peaks[0].f,peaks[0].w,peaks[0].h,peaks[0].bad)==(440_625_000,40,128,0)
    r=policy.push(peaks,2,440_624_000,20,25_000,0,-125,6,0)
    assert r.committed==1 and r.needs_read==0
    assert (peaks[0].f,peaks[0].w,peaks[0].h)==(440_624_000,20,152)
    # K6 caps repeated caret lifting at 152 (19 pixels).
    assert policy.push(peaks,2,440_624_000,20,25_000,0,-125,6,0).committed
    assert peaks[0].h==152

def test_noise_bumps_are_bad_until_retries_or_settled_confirm(policy):
    peaks=(Peak*1)()
    r=policy.push(peaks,1,146_520_000,10,5000,23,-125,6,0)
    assert r.committed==1
    assert peaks[0].bad==6 and peaks[0].h==64
    for expected in range(5,0,-1):
        r=policy.push(peaks,1,146_520_000,10,5000,23,-125,6,0)
        assert r.committed==0 and peaks[0].bad==expected
    # Due now, but no budget: leave one countdown for next sweep.
    r=policy.push(peaks,1,146_520_000,10,5000,0,-125,6,0)
    assert r.needs_read==0 and peaks[0].bad==1
    r=policy.push(peaks,1,146_520_000,10,5000,0,-125,6,1)
    assert r.needs_read==1 and r.slot==0
    policy.finish(peaks,1,0,146_520_000,10,-75,-125,6)
    assert peaks[0].bad==0 and peaks[0].h==128

def test_in_sweep_settled_value_confirms_without_extra_read(policy):
    peaks=(Peak*2)()
    assert policy.push(peaks,2,162_550_000,20,5000,65,-125,6,0).committed
    assert peaks[0].bad==0
    peaks[0].bad=6
    # An existing bad caret is confirmed, without increasing height.
    assert policy.push(peaks,2,162_550_000,10,5000,70,-125,6,0).committed
    assert (peaks[0].bad,peaks[0].h,peaks[0].w)==(0,128,10)

def test_nearest_match_and_first_lowest_replacement(policy):
    peaks=(Peak*3)(Peak(440_600_000,10,64,0),Peak(440_800_000,10,64,0),Peak(441_000_000,10,10,0))
    assert policy.push(peaks,3,441_200_000,10,25_000,60,-125,6,0).committed
    assert peaks[2].f==441_200_000
    peaks[1].h=10
    assert policy.push(peaks,3,441_500_000,10,25_000,60,-125,6,0).committed
    assert peaks[1].f==441_500_000

def test_two_independently_confirmed_wide_fm_lobes_are_one_channel(policy):
    # K6's wide RX response to a 440.625 carrier can report strong
    # actual read positions 19 kHz apart. On the 25-kHz raster, both
    # indicate 440.625 and should be one hop/caret, not two flanking it.
    peaks=(Peak*2)(Peak(440_618_000,10,64,0),Peak(0,0,0,0))
    assert policy.align_channel(peaks,2,440_637_000,25_000,430_000_000)==440_625_000
    assert peaks[0].f==440_625_000
    assert peaks[0].w==10  # no invented confidence/precision
    # A genuinely independent 25-kHz channel stays separate.
    assert policy.align_channel(peaks,2,440_875_000,25_000,430_000_000)==440_875_000
    # The same unconfirmed noise bump cannot relocate another signal.
    peaks[0].bad=6;peaks[0].f=440_618_000
    assert policy.align_channel(peaks,2,440_637_000,25_000,430_000_000)==440_637_000
    assert peaks[0].f==440_618_000
    # Within half-channel, ordinary peak matching already applies.
    peaks[0].bad=0
    assert policy.align_channel(peaks,2,440_626_000,25_000,430_000_000)==440_626_000


def test_rise_gate_preserves_k6_budget_stale_and_noise_rejection(policy):
    assert policy.rising(-70,89,90,1,4,0,0)==1
    assert policy.rising(-70,89,90,0,4,0,0)==0
    assert policy.rising(-70,89,90,1,0,0,0)==0
    assert policy.rising(-70,89,90,1,4,0,1)==0
    assert policy.rising(-92,100,90,1,4,0,0)==0
    assert policy.rising(-70,175,90,1,4,0,0)==0
    assert policy.rising(-70,175,90,1,4,1,0)==1

def test_jump_selection_filters_bad_out_of_band_and_raster(policy):
    peaks=(Peak*4)(Peak(440_610_000,10,64,0),Peak(440_640_000,20,120,0),
                   Peak(440_590_000,10,80,0),Peak(440_612_000,10,152,5))
    idx=C.c_uint(77);hz=C.c_uint32()
    def choose(direction):
        ret=policy.jump(peaks,4,440_600_000,430_000_000,450_000_000,
                        25_000,direction,C.byref(idx),C.byref(hz))
        return ret,idx.value,hz.value
    assert choose(+1)==(1,1,440_650_000)
    assert choose(-1)==(0,1,440_650_000) # 440.590 rounds to 440.600, center excluded
    peaks[2].f=440_560_000
    assert choose(-1)==(1,2,440_550_000)
    peaks[2].bad=1
    assert choose(-1)[0]==0

def test_source_uses_one_shared_policy_on_k6_and_uv21():
    a=(ROOT/'c/k6/mod/surf.c').read_text()
    b=(ROOT/'radios/uv21-reference/flux_panel.c').read_text()
    for n in ('flux_surf_peak_offer','flux_surf_peak_finish','flux_surf_peak_select','flux_surf_peak_confirm_rise'):
        assert n in a
    assert 'flux_surf_peak_offer' in b
    assert 'flux_surf_peak_heard(scan_peaks' not in b
