"""Flux K6 facility/severity router against the real resident C queue.

No serial port or real radio is touched. Verify route independence, origin
authentication, local ACK, priority, overflow, and callback-safe radio ingress.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
MOD=ROOT/"c/k6/mod"

class Notice(C.Structure):
    _fields_=[
        ("sequence",C.c_uint32),("created_ms",C.c_uint32),
        ("ttl_ms",C.c_uint32),("nonce",C.c_uint32),
        ("source",C.c_uint16),("kind",C.c_uint8),("action",C.c_uint8),
        ("unread",C.c_uint8),("length",C.c_uint8),
        ("callsign",C.c_uint8*8),("text",C.c_uint8*24),
    ]

SOURCE=r'''
#include "k6_shared_resident_probe.c"
#include "k6_shared_vfo_readout.c"
#include "k6_native_inbox_host.c"
int boot(void) {return k6_shared_probe_init();}
int host(unsigned reason,unsigned context) {
  uint32_t seq;
  return k6ss_publish_host_event(&K6_SHARED_RESIDENT,500,
      (uint8_t)reason,context,&seq);
}
int send_radio(unsigned mode,unsigned generation) {
  return k6_shared_notice_radio_frame((uint16_t)mode,generation);
}
int publish_untrusted(unsigned src,unsigned kind,unsigned reason) {
  static const uint8_t t[]="TEST RADIO";
  uint32_t seq;
  return k6sn_publish(&K6_SHARED_RESIDENT.notifications,500,(uint16_t)src,
      (uint8_t)kind,K6SN_ACT_ACK,0,0,t,10,
      ((uint32_t)reason<<24)|11,3600000,&seq);
}
unsigned vfo(void) {return k6_shared_vfo_unread();}
unsigned led(void) {return k6_shared_notification_led();}
unsigned shelf(void) {return K6_SHARED_RESIDENT.notifications.count;}
unsigned unread(void) {return K6_SHARED_RESIDENT.notifications.unread;}
int copy(unsigned index,k6sn_notice_t *out){return k6_inbox_copy(index,out);}
int ack(uint32_t sequence) {return k6_inbox_local_action(sequence,K6SN_ACT_ACK);}
uint32_t serial_take(void) {return k6_shared_notify_serial_take();}
unsigned route(unsigned f,unsigned l){return k6ne_route(f,l);}
int class_host(unsigned reason,unsigned *f,unsigned *l){
  return k6ne_host_class(reason,f,l);
}
int battery(unsigned bars) {return k6_shared_probe_battery(bars);}
int rxframe(unsigned mode,unsigned gen){return k6_shared_notice_radio_frame((uint16_t)mode,gen);}
'''

@pytest.fixture(scope="module")
def c(tmp_path_factory):
    if not shutil.which("cc"):
        pytest.skip("native C compiler unavailable")
    tmp=tmp_path_factory.mktemp("notifyengine")
    src=tmp/"engine.c";src.write_text(SOURCE)
    so=tmp/"engine.so"
    subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror",
        "-shared","-fPIC","-I",str(MOD),str(src),"-o",str(so)],
        check=True,capture_output=True,text=True,timeout=30)
    lib=C.CDLL(str(so))
    for name,args,ret in (
        ("boot",[],C.c_int),("host",[C.c_uint,C.c_uint],C.c_int),
        ("send_radio",[C.c_uint,C.c_uint],C.c_int),
        ("publish_untrusted",[C.c_uint,C.c_uint,C.c_uint],C.c_int),
        ("vfo",[],C.c_uint),("led",[],C.c_uint),
        ("shelf",[],C.c_uint),("unread",[],C.c_uint),
        ("copy",[C.c_uint,C.POINTER(Notice)],C.c_int),
        ("ack",[C.c_uint32],C.c_int),
        ("serial_take",[],C.c_uint32),
        ("route",[C.c_uint,C.c_uint],C.c_uint),
        ("class_host",[C.c_uint,C.POINTER(C.c_uint),C.POINTER(C.c_uint)],C.c_int),
        ("battery",[C.c_uint],C.c_int),
        ("rxframe",[C.c_uint,C.c_uint],C.c_int),
    ):
        f=getattr(lib,name);f.argtypes=args;f.restype=ret
    return lib

@pytest.fixture
def engine(c):
    assert c.boot()==0
    assert c.shelf()==c.unread()==c.vfo()==c.led()==0
    assert c.serial_take()==0
    return c

def notice(c,index=0):
    out=Notice()
    assert c.copy(index,C.byref(out))==0
    return out

def decode_event(code):
    return ((code>>24)&255,(code>>16)&255,code&65535)

def test_routing_matrix_and_invalid_classifications(engine):
    c=engine
    for facility in range(1,7):
        assert c.route(facility,0)==1
        assert c.route(facility,1)==3
        assert c.route(facility,3)==15
        assert c.route(facility,4)==15
        assert c.route(facility,5)==15
    assert c.route(2,2)==15
    assert c.route(1,2)==14
    for f,l in [(0,3),(7,3),(1,6)]:
        assert c.route(f,l)==0

@pytest.mark.parametrize("reason,facility,level",[
    (1,6,3),(2,6,1),(3,3,3),(4,3,4),
    (5,5,4),(6,4,3),(7,1,1),(8,5,4),
])
def test_host_reason_fixed_facility_and_severity(engine,reason,facility,level):
    f=C.c_uint();l=C.c_uint()
    assert engine.class_host(reason,C.byref(f),C.byref(l))==0
    assert (f.value,l.value)==(facility,level)
    assert engine.host(reason,reason*7)==0
    assert engine.shelf()==1
    # INFO is in the Inbox, not an unread warning on VFO or PWM.
    assert engine.vfo()==(0 if level==1 else 1)
    assert engine.led()==(0 if level==1 else (3 if level>=4 else 2))
    n=notice(engine)
    assert n.kind==(1 if reason in (2,7) else 2)
    assert n.source==0
    assert n.unread==1
    assert (n.nonce>>24)==reason

def test_radio_rx_is_metadata_only_and_not_system_event(engine):
    c=engine
    assert c.rxframe(0x0200,41)==0
    n=notice(c)
    assert n.source==0x0200
    assert n.kind==3  # MODEM, not falsely claiming a decoded message
    assert bytes(n.text[:n.length])==b"RX FRAME"
    assert n.callsign[0]==0
    assert c.vfo()==1
    assert c.led()==1
    assert decode_event(c.serial_take())==(2,2,0x0200)
    assert c.serial_take()==0
    assert c.rxframe(0x0200,41)==1  # duplicate cannot re-alert
    assert c.serial_take()==0
    assert c.ack(n.sequence)==0
    assert c.vfo()==0 and c.led()==0
    assert c.rxframe(0,42)==-1
    assert c.rxframe(65535,42)==-1
    assert c.rxframe(2,0)==-1

def test_untrusted_packet_cannot_claim_host_severity_or_facility(engine):
    c=engine
    assert c.publish_untrusted(9,2,4)==-5  # cannot impersonate ERROR
    assert c.publish_untrusted(9,1,6)==-5
    assert c.vfo()==c.led()==0
    # Host nonce bits in a legitimate untrusted MODEM notification are NOT
    # treated as trusted host reason data.
    assert c.publish_untrusted(9,3,4)==0
    assert c.vfo()==1 and c.led()==1
    assert c.serial_take()==0
    n=notice(c)
    assert n.source==9 and n.kind==3

def test_info_plus_warning_prioritizes_led_and_ack_restores_info_only(engine):
    c=engine
    assert c.host(2,1)==0    # quiet serial READY
    assert c.vfo()==0 and c.led()==0
    assert c.host(6,1)==0    # POWER WARNING
    assert c.vfo()==1 and c.led()==2
    assert c.host(4,1)==0    # MODEM ERROR
    assert c.vfo()==2 and c.led()==3
    assert c.ack(notice(c,2).sequence)==0
    assert c.vfo()==1 and c.led()==2
    assert c.ack(notice(c,1).sequence)==0
    assert c.vfo()==0 and c.led()==0
    assert c.shelf()==3 and c.unread()==1

def test_battery_low_serial_independent_from_inbox_full(engine):
    c=engine
    for reason in (1,3,4,5):
        assert c.host(reason,1)==0
    assert c.shelf()==4
    assert c.battery(0)==0
    assert c.battery(0)==0
    assert c.battery(0)==0  # full shelf -> 0 for Inbox
    # The low-battery source raises serial even when Inbox is full.
    events=[]
    while True:
        event=c.serial_take()
        if event==0:break
        events.append(decode_event(event))
    assert (4,3,6) in events

def test_no_incorrect_serial_when_battery_has_not_latched(engine):
    c=engine
    assert c.battery(1)==0
    assert c.battery(0)==0
    assert c.battery(0)==0
    assert c.serial_take()==0
    assert c.battery(0)==1
    assert decode_event(c.serial_take())==(4,3,6)

def test_led_owner_and_build_compatibility():
    root=ROOT/"firmware/k6-aura"
    timed=(root/"apply-inbox-led-tim17.py").read_text()
    assert "K6_INBOX_TIM17_PWM_BEGIN" in timed
    assert "LEGACY_MIGRATIONS" in timed
    assert "k6_shared_notification_led()" in timed
    assert "self.led_pwm_stop()" in timed
    assert "pattern == 0" in timed
    assert "last_pattern" in timed
    assert "Self::led_wr(0x4001_4834, duty)" in timed
    assert "300" in timed and "400" in timed
    routing=(root/"apply-notification-routing.py").read_text()
    assert "K6_NOTIFICATION_ROUTER_SERIAL_BEGIN" in routing
    assert 'rl!("NOTIFY facility={} level={} code={}"' in routing
    assert 'dln!(dbg, "NOTIFY facility=' not in routing.split("LEGACY_SERIAL_BODY=")[0]
    assert "K6_NOTIFICATION_ROUTER_RX_BEGIN" in routing
    assert "no untrusted packet text" in routing.lower() or "no untrusted packet" in routing.lower()
    assert "apply-notification-routing.py" in (root/"build-fd6818b.sh").read_text()
