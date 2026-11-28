"""Real C host-event mapping, not on-radio event wiring or transmission."""
from __future__ import annotations
import ctypes as C
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
MOD=ROOT/'c/k6/mod'

class Notice(C.Structure):
    _fields_=[('sequence',C.c_uint32),('created_ms',C.c_uint32),
              ('ttl_ms',C.c_uint32),('nonce',C.c_uint32),('source',C.c_uint16),
              ('kind',C.c_uint8),('action',C.c_uint8),('unread',C.c_uint8),
              ('length',C.c_uint8),('callsign',C.c_uint8*8),('text',C.c_uint8*24)]

class Activity(C.Structure):
    _fields_=[(field,C.c_uint8) for field in ('tx','ptt','foreground','serial_busy','rigctld',
                                               'iq_capture','install','modem_dispatch')]

SHIM=r'''
#include "k6_shared_host_events.h"
static k6ss_bus_t s;
int boot(uint32_t now,unsigned minutes){return k6ss_init(&s,now,minutes);}
int report(uint32_t now,unsigned reason,uint32_t context,uint32_t *seq){
 return k6ss_publish_host_event(&s,now,(uint8_t)reason,context,seq);}
int item(unsigned index,k6sn_notice_t *out){return k6sn_get(&s.notifications,index,out);}
unsigned count(void){return s.notifications.count;}
unsigned unread(void){return s.notifications.unread;}
int user_action(uint32_t seq,unsigned act,unsigned gesture,uint8_t *intent){
 return k6sn_user_action(&s.notifications,seq,act,gesture,intent);}
unsigned pattern(unsigned tx,unsigned low,unsigned error){return k6ss_led(&s,tx,low,error);}
uint32_t bits(k6ss_host_activity_t *a){return k6ss_activity_bits(a);}
unsigned poll(uint32_t ms,k6ss_host_activity_t *a){return k6ss_poll_host(&s,ms,a);}
void phase(unsigned tnc){s.packets.tnc_active=(uint8_t)tnc;}
int stage(uint32_t now,const uint8_t *payload,unsigned n,uint32_t *g){
 return k6mb_stage(&s.packets,now,0x200,K6MB_CAP_TX,payload,n,1000,g);}
int claim(uint32_t now,uint32_t g,unsigned caps){uint8_t data[128];unsigned n=0;
 return k6mb_claim(&s.packets,now,0x200,(uint16_t)caps,g,data,128,&n);}
int complete(uint32_t g,int result){return k6mb_complete(&s.packets,g,result);}
int report_packet(uint32_t now,uint32_t *seq){return k6ss_report_packet_result(&s,now,seq);}
int host_rx(uint32_t now,const uint8_t *data,unsigned n,uint32_t *g,int *notice){
 static const uint8_t call[8]={'K','7','A','B','C',0,0,0};
 return k6ss_host_rx(&s,now,0x200,data,n,call,(const uint8_t*)"RX PAYLOAD",10,g,notice);
}
unsigned rx_count(void){return s.packets.rx_count;}
'''

@pytest.fixture(scope='module')
def lib(tmp_path_factory):
    if not shutil.which('cc'):pytest.skip('No native C compiler')
    folder=tmp_path_factory.mktemp('shared_host_events')
    source=folder/'host.c';source.write_text(SHIM)
    so=folder/'host.so'
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-shared','-fPIC',
                    '-I',str(MOD),str(source),'-o',str(so)],
                   capture_output=True,check=True,timeout=20)
    c=C.CDLL(str(so))
    signatures={
        'boot':([C.c_uint32,C.c_uint],C.c_int),
        'report':([C.c_uint32,C.c_uint,C.c_uint32,C.POINTER(C.c_uint32)],C.c_int),
        'item':([C.c_uint,C.POINTER(Notice)],C.c_int),
        'count':([],C.c_uint), 'unread':([],C.c_uint),
        'user_action':([C.c_uint32,C.c_uint,C.c_uint,C.POINTER(C.c_uint8)],C.c_int),
        'pattern':([C.c_uint,C.c_uint,C.c_uint],C.c_uint),
        'bits':([C.POINTER(Activity)],C.c_uint32),
        'poll':([C.c_uint32,C.POINTER(Activity)],C.c_uint),
        'phase':([C.c_uint],None),
        'stage':([C.c_uint32,C.c_char_p,C.c_uint,C.POINTER(C.c_uint32)],C.c_int),
        'claim':([C.c_uint32,C.c_uint32,C.c_uint],C.c_int),
        'complete':([C.c_uint32,C.c_int],C.c_int),
        'report_packet':([C.c_uint32,C.POINTER(C.c_uint32)],C.c_int),
        'host_rx':([C.c_uint32,C.c_char_p,C.c_uint,C.POINTER(C.c_uint32),C.POINTER(C.c_int)],C.c_int),
        'rx_count':([],C.c_uint),
    }
    for name,(args,res) in signatures.items():
        f=getattr(c,name);f.argtypes=args;f.restype=res
    return c

@pytest.fixture
def bus(lib):
    assert lib.boot(0,5)==0
    return lib


def report(c,reason,context=0,now=0):
    out=C.c_uint32()
    rc=c.report(now,reason,context,C.byref(out))
    return rc,out.value


def item(c,i=0):
    n=Notice()
    rc=c.item(i,C.byref(n))
    return rc,n


def action(c,seq,what=1,gesture=1):
    intent=C.c_uint8(0xFF)
    rc=c.user_action(seq,what,gesture,C.byref(intent))
    return rc,intent.value


def test_host_reason_maps_exact_fixed_text_and_action_not_arbitrary_data(bus):
    expected=[(1,b'SERIAL PORT BUSY',2,3),(2,b'SERIAL READY',1,1),
              (3,b'PACKET RX FULL',2,1),(4,b'MODEM UNAVAILABLE',2,1),
              (5,b'MODULE INSTALL FAILED',2,3),(6,b'LOW BATTERY',2,1),
              (7,b'MODULE STOPPED',1,1),(8,b'SPI READ ERROR',2,1)]
    for reason,text,kind,act in expected:
        assert bus.boot(0,5)==0
        rc,seq=report(bus,reason,context=31)
        assert rc==0 and seq==1
        ok,n=item(bus)
        assert ok==0 and n.source==0 and n.kind==kind and n.action==act
        assert bytes(n.text[:n.length])==text
        assert n.ttl_ms==900000
        assert n.nonce!=0 and n.unread==1
    assert report(bus,9)[0]==-1
    assert report(bus,0)[0]==-1


def test_exact_event_dedupe_and_ack_does_not_reawaken(bus):
    assert report(bus,1,context=0)==(0,1)
    assert report(bus,1,context=0,now=100)==(1,1)
    assert bus.count()==bus.unread()==1
    assert action(bus,1,what=1,gesture=0)[0]==-4
    assert action(bus,1)==(0,1)
    assert bus.unread()==0
    assert report(bus,1,context=0,now=200)==(1,1)
    assert bus.unread()==0
    assert report(bus,1,context=1,now=201)==(0,2)
    assert bus.unread()==1
    assert item(bus,1)[1].nonce != item(bus,0)[1].nonce


def test_authorized_recheck_is_an_intent_not_a_retry(bus):
    assert report(bus,5,context=3)==(0,1)
    assert action(bus,1,what=3,gesture=0)[0]==-4
    assert action(bus,1,what=2)[0]==-5
    assert action(bus,1,what=3)==(0,3)
    assert bus.unread()==0
    assert report(bus,5,context=3)==(1,1)
    # RECHECK is an intent, not an automatic retry or module launch.
    assert bus.count()==1 and bus.unread()==0
    assert bus.report_packet(110,C.byref(C.c_uint32()))==-3


def test_host_event_burst_respects_shelf_quota_and_loss_reporting(bus):
    for reason in (1,3,4,5):
        assert report(bus,reason)[0]==0
    assert bus.count()==4
    assert report(bus,6)[0]==-2
    assert bus.count()==4 and bus.unread()==4
    assert bus.pattern(0,0,0)==2
    assert bus.pattern(0,1,0)==3
    assert bus.pattern(1,1,1)==4


@pytest.mark.parametrize('bit,index',[ (1,0),(2,1),(4,2),(8,3),(16,4),(64,5),(128,6),(32,7) ])
def test_explicit_activity_blocks_display_standby(bus,bit,index):
    activity=Activity()
    assert bus.bits(C.byref(activity))==0
    assert bus.poll(300000,C.byref(activity))==2
    setattr(activity,Activity._fields_[index][0],1)
    assert bus.bits(C.byref(activity))==bit
    assert bus.poll(300001,C.byref(activity))==0
    assert bus.poll(400000,C.byref(activity))==0
    setattr(activity,Activity._fields_[index][0],0)
    assert bus.poll(400001,C.byref(activity))==0
    assert bus.poll(430002,C.byref(activity))==1
    assert bus.poll(700002,C.byref(activity))==2


def test_missing_host_telemetry_fails_awake(bus):
    assert bus.poll(300000,None)==0
    assert bus.poll(800000,None)==0
    activity=Activity()
    assert bus.poll(800001,C.byref(activity))==0
    assert bus.poll(830002,C.byref(activity))==1


def test_no_spurious_events_on_status_poll(bus):
    activity=Activity()
    for t in range(0,1000000,100000):
        bus.poll(t,C.byref(activity))
    assert bus.count()==0
    assert bus.pattern(0,0,0)==0


def test_event_context_high_bits_are_bounded_and_nonzero(bus):
    assert report(bus,1,context=0x01000000)==(0,1)
    # Deliberate 24-bit context token: host must allocate its own token
    assert report(bus,1,context=0x00000000)==(1,1)
    assert item(bus)[1].nonce==(1<<24)


def test_target_m0_compiles_bridge_without_imports(tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('No Cortex M0 clang toolchain')
    source=tmp_path/'bridge.c'
    source.write_text('''#include "k6_shared_host_events.h"\nint test(uint32_t now){k6ss_bus_t b; uint32_t seq=0;
  if(k6ss_init(&b,now,5))return -1;
  return k6ss_publish_host_event(&b,now,K6HE_SERIAL_BUSY,3,&seq);
}\n''')
    out=tmp_path/'m0.o'
    subprocess.run([clang,'--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb',
                    '-Oz','-fropi','-ffreestanding','-fno-builtin','-Wall','-Werror',
                    '-I',str(MOD),'-c',str(source),'-o',str(out)],
                   check=True,capture_output=True,timeout=20)
    assert out.stat().st_size<6000


def test_genuine_mailbox_result_reports_failed_provider_without_retry(bus):
    generation=C.c_uint32()
    sequence=C.c_uint32()
    assert bus.report_packet(100,C.byref(sequence))==-3  # nothing to report
    bus.phase(1)
    assert bus.stage(100,b'ONE FRAME',9,C.byref(generation))==0
    bus.phase(0)
    assert bus.claim(101,generation.value,0)==-5  # wrong caps => failed
    assert bus.report_packet(102,C.byref(sequence))==0
    assert sequence.value==1
    ok,n=item(bus)
    assert ok==0 and bytes(n.text[:n.length])==b'MODEM UNAVAILABLE'
    assert n.kind==2 and n.action==1 and n.source==0
    # Repeated host polling must not produce a second notification or TX.
    assert bus.report_packet(103,C.byref(sequence))==1
    assert bus.count()==bus.unread()==1


def test_sent_packet_does_not_create_spurious_failure(bus):
    gen=C.c_uint32();sequence=C.c_uint32()
    bus.phase(1)
    assert bus.stage(100,b'SEND',4,C.byref(gen))==0
    bus.phase(0)
    assert bus.claim(101,gen.value,1)==0
    assert bus.complete(gen.value,0)==0
    assert bus.report_packet(102,C.byref(sequence))==-3
    assert bus.count()==0


def test_actual_packet_ring_full_triggers_bounded_host_alert_not_injection(bus):
    for i in range(4):
        g=C.c_uint32();n=C.c_int()
        assert bus.host_rx(10+i,bytes([i]),1,C.byref(g),C.byref(n))==0
        assert g.value>0
    assert bus.rx_count()==4
    g=C.c_uint32();n=C.c_int()
    assert bus.host_rx(20,b'RF ERASE ALL',12,C.byref(g),C.byref(n))==-10
    assert bus.rx_count()==4
    alerts=[]
    for i in range(bus.count()):
        _,entry=item(bus,i)
        if entry.source==0:alerts.append(bytes(entry.text[:entry.length]))
    assert alerts==[b'PACKET RX FULL']
    # Further malicious packets cannot forge SYSTEM or change the source-0
    # event's fixed text; the shelf deduplicates the same full condition.
    assert bus.host_rx(21,b'SEND 400W',9,C.byref(g),C.byref(n))==-10
    assert bus.rx_count()==4
    assert sum(item(bus,i)[1].source==0 for i in range(bus.count()))==1
