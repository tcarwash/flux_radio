"""Host C and Cortex-M0 shared-services policy tests; no RF, serial or SPI."""
from pathlib import Path
import ctypes as C
import shutil
import subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
MOD=ROOT/'c/k6/mod'

class Notice(C.Structure):
    _fields_=[('sequence',C.c_uint32),('created_ms',C.c_uint32),
              ('ttl_ms',C.c_uint32),('nonce',C.c_uint32),('source',C.c_uint16),
              ('kind',C.c_uint8),('action',C.c_uint8),('unread',C.c_uint8),
              ('length',C.c_uint8),('callsign',C.c_uint8*8),('text',C.c_uint8*24)]

SHIM=r'''
#include "k6_shared_services.h"
static k6ss_bus_t b;
int boot(uint32_t now, unsigned timeout){return k6ss_init(&b,now,timeout);}
unsigned bus_bytes(void){return sizeof(k6ss_bus_t);}
unsigned notice_bytes(void){return sizeof(k6sn_notice_t);}
unsigned shelf_bytes(void){return sizeof(k6sn_box_t);}
int publish(uint32_t now,uint16_t source,uint8_t kind,uint8_t action,uint8_t trusted,
            const uint8_t *call,const uint8_t *text,unsigned n,uint32_t nonce,
            uint32_t ttl,uint32_t *seq){return k6sn_publish(&b.notifications,now,source,
            kind,action,trusted,call,text,n,nonce,ttl,seq);}
void expire(uint32_t now){k6sn_expire(&b.notifications,now);}
int get(unsigned index,k6sn_notice_t *out){return k6sn_get(&b.notifications,index,out);}
int act(uint32_t seq,unsigned action,unsigned gesture,uint8_t *intent){
  return k6sn_user_action(&b.notifications,seq,action,gesture,intent);
}
unsigned cnt(void){return b.notifications.count;}
unsigned unread(void){return b.notifications.unread;}
uint32_t rejects(void){return b.notifications.rejected_full;}
uint32_t expiration_count(void){return b.notifications.expired;}
unsigned led(unsigned tx,unsigned low,unsigned error){return k6ss_led(&b,tx,low,error);}
unsigned idle(uint32_t now,uint32_t blockers){return k6ss_display(&b,now,blockers);}
int wake(uint32_t now,unsigned user){return k6sd_wake(&b.standby,now,user);}
int config(uint32_t now,unsigned timeout,unsigned user){return k6sd_configure(&b.standby,now,timeout,user);}
uint32_t deferred(void){return b.standby.deferred;}
uint32_t wakes(void){return b.standby.wakes;}
unsigned timeout(void){return b.standby.idle_minutes;}
void tnc(unsigned value){b.packets.tnc_active=(uint8_t)value;}
int stage(uint32_t now,const uint8_t *data,unsigned len,uint32_t *gen){
  return k6mb_stage(&b.packets,now,0x200,K6MB_CAP_TX,data,len,1000u,gen);
}
int claim(uint32_t now,uint32_t gen){uint8_t out[128];unsigned n=0;
  return k6mb_claim(&b.packets,now,0x200,K6MB_CAP_TX,gen,out,128,&n);
}
int complete(uint32_t gen,int result){return k6mb_complete(&b.packets,gen,result);}
int release(void){return k6mb_release(&b.packets);}
int rx_put(uint32_t now,uint16_t mode,const uint8_t *data,unsigned len,
           const uint8_t *call,const uint8_t *preview,unsigned plen,
           uint32_t *gen,int *notice){return k6ss_rx_put(&b,now,mode,data,len,
           call,preview,plen,gen,notice);}
int rx_take(uint8_t *out,unsigned cap,uint16_t *mode,unsigned *len){
  return k6mb_rx_take(&b.packets,out,cap,mode,len);
}
unsigned rx_count(void){return b.packets.rx_count;}
unsigned missing_notices(void){return b.rx_without_notice;}
'''

@pytest.fixture(scope='module')
def lib(tmp_path_factory):
    cc=shutil.which('cc')
    if not cc:pytest.skip('Host C compiler unavailable')
    out=tmp_path_factory.mktemp('shared_services')
    source=out/'shared.c';source.write_text(SHIM)
    library=out/'shared.so'
    subprocess.run([cc,'-std=c11','-O2','-Wall','-Wextra','-Werror',
                    '-shared','-fPIC','-I',str(MOD),str(source),'-o',str(library)],
                   check=True,capture_output=True,timeout=20)
    c=C.CDLL(str(library))
    specs={
      'boot':([C.c_uint32,C.c_uint],C.c_int),
      'bus_bytes':([],C.c_uint), 'notice_bytes':([],C.c_uint),
      'shelf_bytes':([],C.c_uint),
      'publish':([C.c_uint32,C.c_uint16,C.c_uint8,C.c_uint8,C.c_uint8,
                  C.c_char_p,C.c_char_p,C.c_uint,C.c_uint32,C.c_uint32,C.POINTER(C.c_uint32)],C.c_int),
      'expire':([C.c_uint32],None), 'get':([C.c_uint,C.POINTER(Notice)],C.c_int),
      'act':([C.c_uint32,C.c_uint,C.c_uint,C.POINTER(C.c_uint8)],C.c_int),
      'cnt':([],C.c_uint), 'unread':([],C.c_uint),
      'rejects':([],C.c_uint32),'expiration_count':([],C.c_uint32),
      'led':([C.c_uint,C.c_uint,C.c_uint],C.c_uint),
      'idle':([C.c_uint32,C.c_uint32],C.c_uint),
      'wake':([C.c_uint32,C.c_uint],C.c_int),
      'config':([C.c_uint32,C.c_uint,C.c_uint],C.c_int),
      'deferred':([],C.c_uint32),'wakes':([],C.c_uint32),
      'timeout':([],C.c_uint), 'tnc':([C.c_uint],None),
      'stage':([C.c_uint32,C.c_char_p,C.c_uint,C.POINTER(C.c_uint32)],C.c_int),
      'claim':([C.c_uint32,C.c_uint32],C.c_int),
      'complete':([C.c_uint32,C.c_int],C.c_int),
      'release':([],C.c_int),
      'rx_put':([C.c_uint32,C.c_uint16,C.c_char_p,C.c_uint,C.c_char_p,C.c_char_p,
                 C.c_uint,C.POINTER(C.c_uint32),C.POINTER(C.c_int)],C.c_int),
      'rx_take':([C.c_char_p,C.c_uint,C.POINTER(C.c_uint16),C.POINTER(C.c_uint)],C.c_int),
      'rx_count':([],C.c_uint), 'missing_notices':([],C.c_uint)
    }
    for name,(args,res) in specs.items():
        f=getattr(c,name);f.argtypes=args;f.restype=res
    return c

@pytest.fixture
def bus(lib):
    assert lib.boot(0,5)==0
    return lib


def publish(c,source=0,kind=1,action=1,trusted=1,text=b'System OK',
            now=0,nonce=1,ttl=60_000,call=None):
    seq=C.c_uint32(0)
    status=c.publish(now,source,kind,action,trusted,call,text,len(text),nonce,ttl,C.byref(seq))
    return status,seq.value


def get(c,i=0):
    n=Notice()
    rc=c.get(i,C.byref(n))
    return rc,n


def act(c,seq,kind=1,gesture=1):
    intent=C.c_uint8(0xFF)
    rc=c.act(seq,kind,gesture,C.byref(intent))
    return rc,intent.value


def packet_rx(c,payload=b'\x01\x00\x02',preview=b'Hello from K7ABC',mode=0x200,now=10):
    generation=C.c_uint32(0);notice=C.c_int(99)
    rc=c.rx_put(now,mode,payload,len(payload),b'K7ABC\0\0\0',preview,len(preview),
                C.byref(generation),C.byref(notice))
    return rc,generation.value,notice.value


def test_bounded_layout_and_retained_api27_packet_bus(lib):
    assert lib.notice_bytes()==C.sizeof(Notice)
    assert lib.shelf_bytes() <= 320
    assert lib.bus_bytes()>lib.shelf_bytes()
    assert lib.bus_bytes()<1400
    # No host-resident allocation is made by a type definition.


def test_typed_system_message_from_host_and_module_inbox(bus):
    status,seq=publish(bus,nonce=10,kind=1,action=3)
    assert (status,seq)==(0,1)
    rc,n=get(bus)
    assert rc==0 and n.sequence==seq and n.source==0
    assert n.kind==1 and n.action==3 and n.unread==1
    assert bytes(n.text[:n.length])==b'System OK'
    status,peer=publish(bus,source=0x200,kind=4,action=2,trusted=0,
                        text=b'CQ hello',call=b'K7ABC\0\0\0',nonce=11)
    assert (status,peer)==(0,2)
    rc,n=get(bus,1)
    assert rc==0 and n.source==0x200 and n.kind==4
    assert bytes(n.callsign)==b'K7ABC\0\0\0'
    assert bus.unread()==2
    assert get(bus,3)[0]==-3


def test_untrusted_modem_cannot_forge_system_actions_or_commands(bus):
    for source,kind,action,trusted in [
        (0x200,1,3,0),(0x200,2,1,0),(0x200,4,3,0),
        (0,4,2,0),(0x200,1,1,1),(0,4,2,1)]:
        assert publish(bus,source=source,kind=kind,action=action,
                       trusted=trusted)[0]==-5
    assert bus.cnt()==0
    # Text that resembles a command remains inert, even as display text.
    rc,seq=publish(bus,source=0x200,kind=4,action=2,trusted=0,
                   text=b'!RUN TX; ERASE SPI',nonce=72)
    assert rc==0
    assert act(bus,seq,3)[0]==-5  # cannot request RECHECK from arbitrary OTA
    assert act(bus,seq,2,gesture=0)[0]==-4
    assert act(bus,seq,2)==(0,2)  # intent only, caller gets no executable text
    assert bus.unread()==0
    rc,notice=get(bus)
    assert rc==0 and bytes(notice.text[:notice.length])==b'!RUN TX; ERASE SPI'


def test_dedupe_no_unack_and_explicit_dismiss(bus):
    rc,seq=publish(bus,source=4,kind=3,action=1,trusted=0,
                   text=b'Hello',nonce=4,now=20)
    assert (rc,seq)==(0,1)
    assert publish(bus,source=4,kind=3,action=1,trusted=0,
                   text=b'Replayed',nonce=4,now=40)==(1,seq)
    assert bus.cnt()==bus.unread()==1
    assert act(bus,seq,gesture=0)[0]==-4
    assert bus.unread()==1
    assert act(bus,seq)==(0,1)
    assert bus.unread()==0
    assert publish(bus,source=4,kind=3,action=1,trusted=0,
                   text=b'Replayed',nonce=4,now=45)==(1,seq)
    assert bus.unread()==0
    assert act(bus,seq,4)==(0,4)
    assert bus.cnt()==0
    assert act(bus,seq)[0]==-3


def test_module_quota_and_reserved_system_slot(bus):
    for n in (1,2):
        assert publish(bus,source=0x200,kind=4,action=2,trusted=0,nonce=n)[0]==0
    assert publish(bus,source=0x200,kind=4,action=2,trusted=0,nonce=3)[0]==-2
    assert publish(bus,source=0x201,kind=4,action=2,trusted=0,nonce=4)[0]==0
    assert publish(bus,source=0x202,kind=4,action=2,trusted=0,nonce=5)[0]==-2
    assert bus.cnt()==3 and bus.unread()==3
    assert publish(bus,source=0,kind=2,action=3,trusted=1,nonce=6)[0]==0
    assert bus.cnt()==4 and bus.unread()==4
    assert publish(bus,source=0,kind=1,action=1,trusted=1,nonce=7)[0]==-2
    assert bus.rejects()==3
    # Oldest ACKed notice may be evicted, but unread entries are never lost.
    old=get(bus)[1].sequence
    assert act(bus,old)[0]==0
    assert publish(bus,source=0,kind=1,action=1,trusted=1,nonce=7)[0]==0
    assert bus.cnt()==4 and bus.unread()==4
    assert get(bus)[1].sequence!=old


def test_age_expiry_wrap_and_no_repeated_unread(bus):
    now=0xFFFFFF00
    assert publish(bus,now=now,nonce=10,ttl=1000)[0]==0
    assert publish(bus,now=now,source=0x200,kind=3,action=2,trusted=0,
                   nonce=11,ttl=0)[0]==0
    bus.expire(0x000000F0)
    assert bus.cnt()==2
    bus.expire(0x00000300)
    assert bus.cnt()==1 and bus.unread()==1 and bus.expiration_count()==1
    assert get(bus)[1].nonce==11
    assert publish(bus,ttl=86400001)[0]==-1


def test_validate_text_callsign_bounds_and_source_quota(bus):
    for text in (b'',b'x'*25,b'bad\nline',b'\xff',b'hello\x00'):
        assert publish(bus,text=text,nonce=2)[0]==-1
    for call in (b'7\x00',b'LOWERcase',b'NOCALLS',b'K7ABC\x00X\x00'):
        assert publish(bus,source=55,kind=4,action=2,trusted=0,
                       call=call,nonce=3)[0]==-1
    assert bus.cnt()==0


def test_notification_led_priority_tx_battery_error_unread_breathe(bus):
    assert bus.led(0,0,0)==0
    rc,seq=publish(bus,source=13,kind=4,action=2,trusted=0)
    assert rc==0
    assert bus.led(0,0,0)==1
    assert bus.led(0,0,1)==2
    assert bus.led(0,1,1)==3
    assert bus.led(1,1,1)==4
    assert act(bus,seq)==(0,1)
    assert bus.led(0,0,0)==0
    assert publish(bus,kind=2,action=3,nonce=91)[0]==0
    assert bus.led(0,0,0)==2
    assert act(bus,2)==(0,1)
    assert bus.led(0,0,0)==0


def test_recheck_requires_system_source_user_and_exact_event(bus):
    rc,seq=publish(bus,kind=2,action=3,nonce=100)
    assert rc==0
    assert act(bus,seq,3,gesture=0)[0]==-4
    assert act(bus,seq,2)[0]==-5
    assert act(bus,seq,3)==(0,3)
    assert bus.unread()==0
    assert act(bus,seq,3)==(0,3)
    assert act(bus,seq+1,3)[0]==-3


def test_display_only_standby_wake_and_disabled_off(bus):
    assert bus.idle(0,0)==0
    assert bus.idle(29_999,0)==0
    assert bus.idle(30_000,0)==1
    assert bus.idle(299_999,0)==1
    assert bus.idle(300_000,0)==2
    assert bus.wake(301_000,0)==-2
    assert bus.idle(301_000,0)==2
    assert bus.wake(301_000,1)==0
    assert bus.wakes()==1 and bus.idle(301_000,0)==0
    assert bus.config(310_000,15,0)==-2
    assert bus.config(310_000,15,1)==0
    assert bus.timeout()==15 and bus.idle(340_000,0)==1
    assert bus.config(350_000,0,1)==0
    assert bus.idle(40_000_000,0)==0
    assert bus.config(500_000,3,1)==-1


@pytest.mark.parametrize('busy',[1,2,4,8,16,32,64,128])
def test_busy_modes_prevent_sleep_and_release_restart_timer(bus,busy):
    assert bus.idle(299_999,busy)==0
    assert bus.deferred()==1
    assert bus.idle(300_000,busy)==0
    assert bus.idle(600_000,busy)==0
    assert bus.idle(600_001,0)==0
    assert bus.idle(630_002,0)==1
    assert bus.idle(900_003,0)==2


def test_clock_wrap_and_ambiguous_backward_jump_fail_awake(bus):
    assert bus.boot(0xFFFFFF00,5)==0
    assert bus.idle(0x00008000,0)==1
    assert bus.idle(0x00000010,0)==0  # backwards (ambiguous) rebases, fails awake
    assert bus.idle(0x0000753F,0)==0
    assert bus.idle(0x00007540,0)==1


def test_packet_ownership_defers_standby_until_release(bus):
    bus.tnc(1)
    assert bus.idle(400_000,0)==0
    generation=C.c_uint32()
    assert bus.stage(400_001,b'PACKET',6,C.byref(generation))==0
    assert bus.idle(500_000,0)==0
    bus.tnc(0)
    assert bus.claim(500_001,generation.value)==-6  # TTL expired
    assert bus.idle(500_002,0)==0  # packet FAILED is no longer active
    assert bus.release()==0
    assert bus.idle(530_003,0)==1


def test_shared_packet_rx_ingress_and_notification_fail_is_nonfatal(bus):
    rc,gen,notice=packet_rx(bus)
    assert rc==0 and gen and notice==0
    assert bus.rx_count()==1 and bus.cnt()==1
    n=get(bus)[1]
    assert n.source==0x200 and n.kind==4 and n.action==2
    assert n.nonce==gen and bytes(n.text[:n.length])==b'Hello from K7ABC'
    assert bus.led(0,0,0)==1
    # Make other sources fill all the module quota. Data still arrives via
    # the packet mailbox, and a loss counter records the missing notification.
    assert publish(bus,source=0x201,kind=4,action=2,trusted=0,nonce=2)[0]==0
    assert publish(bus,source=0x202,kind=4,action=2,trusted=0,nonce=3)[0]==0
    rc,gen,notice=packet_rx(bus,payload=b'NEXT',now=20)
    assert rc==0 and gen and notice==-2
    assert bus.rx_count()==2 and bus.missing_notices()==1
    output=C.create_string_buffer(128);mode=C.c_uint16();length=C.c_uint()
    assert bus.rx_take(output,128,C.byref(mode),C.byref(length))==0
    assert bytes(output[:length.value])==b'\x01\x00\x02'
    assert bus.rx_count()==1


def test_incoming_binary_does_not_create_displayable_action(bus):
    rc,gen,notice=packet_rx(bus,payload=b'\xff\x00\x01',preview=b'\xff')
    assert rc==0 and gen and notice==-1
    assert bus.rx_count()==1 and bus.cnt()==0
    assert bus.missing_notices()==1


def test_m0_cross_compile_without_host_io(tmp_path):
    clang=shutil.which('clang')
    if not clang: pytest.skip('clang unavailable')
    source=tmp_path/'m0.c';source.write_text('''#include "k6_shared_services.h"\n
int sample(uint32_t now){ k6ss_bus_t b; if(k6ss_init(&b,now,5))return -1;
return (int)k6ss_display(&b,now+30000,0)+(int)k6ss_led(&b,0,0,0); }
''')
    obj=tmp_path/'m0.o'
    subprocess.run([clang,'--target=thumbv6m-none-eabi','-mcpu=cortex-m0',
                    '-mthumb','-Oz','-fropi','-ffreestanding','-fno-builtin',
                    '-Wall','-Werror','-I',str(MOD),'-c',str(source),'-o',str(obj)],
                   check=True,capture_output=True,timeout=20)
    assert obj.stat().st_size < 6000


def test_acknowledged_module_entry_reclaimed_without_starving_system_slot(bus):
    entries=[]
    for src in (0x200,0x201,0x202):
        rc,seq=publish(bus,source=src,kind=4,action=2,trusted=0,nonce=src)
        assert rc==0
        entries.append(seq)
    assert bus.cnt()==3
    assert act(bus,entries[0])[0]==0
    # The producer may reuse the acknowledged slot even though the shelf
    # already has its maximum 3 module entries.
    rc,new=publish(bus,source=0x200,kind=4,action=2,trusted=0,nonce=999)
    assert rc==0 and new>entries[-1]
    assert bus.cnt()==3 and bus.unread()==3
    assert all(get(bus,i)[1].sequence!=entries[0] for i in range(3))
    assert publish(bus,source=0,kind=2,action=3,trusted=1,nonce=555)[0]==0
    assert bus.cnt()==4
    # Another non-host message cannot replace a protected system notification.
    assert act(bus,entries[1])[0]==0
    assert publish(bus,source=0x203,kind=4,action=2,trusted=0,nonce=333)[0]==0
    assert bus.cnt()==4 and bus.unread()==4
    assert any(get(bus,i)[1].source==0 for i in range(4))


def test_trust_flag_and_local_gesture_reject_noncanonical_input(bus):
    assert publish(bus,kind=1,trusted=2)[0]==-1
    rc,seq=publish(bus,nonce=7)
    assert rc==0
    assert act(bus,seq,kind=1,gesture=2)[0]==-4
    assert bus.unread()==1


def test_incoming_radio_message_does_not_wake_sleeping_display(bus):
    assert bus.idle(300_001,0)==2
    rc,gen,note=packet_rx(bus,now=300_010)
    assert rc==0 and note==0
    # No OTA message or arbitrary modem can keep the display artificially
    # awake forever. The LED can still advertise unread while RX continues.
    assert bus.idle(300_011,0)==2
    assert bus.led(0,0,0)==1
    assert bus.wake(300_012,0)==-2
    assert bus.idle(300_012,0)==2
    assert bus.wake(300_013,1)==0
    assert bus.idle(300_014,0)==0


def test_packet_ring_overflow_keeps_notifications_and_no_silent_overwrite(bus):
    for i in range(4):
        rc,gen,note=packet_rx(bus,payload=bytes([i]),now=10+i)
        assert rc==0 and gen
    before=(bus.rx_count(),bus.cnt(),bus.missing_notices())
    rc,gen,note=packet_rx(bus,payload=b'EXTRA',now=30)
    assert rc==-10
    assert bus.rx_count()==before[0]==4
    assert bus.cnt()==before[1]
    assert bus.missing_notices()==before[2]
    # All accepted packets remain in order despite notification quota.
    values=[]
    for i in range(4):
        buf=C.create_string_buffer(128);source=C.c_uint16();size=C.c_uint()
        assert bus.rx_take(buf,128,C.byref(source),C.byref(size))==0
        values.append(bytes(buf[:size.value]))
    assert values==[bytes([i]) for i in range(4)]
    assert bus.rx_count()==0


def test_standby_power_restore_resets_nonpersistent_ram_bus(bus):
    assert publish(bus,nonce=11)[0]==0
    assert packet_rx(bus)[0]==0
    assert bus.idle(300_000,0)==2
    # Power restore is a fresh host-owned service instance. No unvalidated
    # auto-replay of mailbox packets, no auto-TX and no stale notifications.
    assert bus.boot(0,5)==0
    assert bus.unread()==bus.cnt()==bus.rx_count()==0
    assert bus.idle(0,0)==0 and bus.led(0,0,0)==0
    assert bus.missing_notices()==0


def test_poll_keeps_quiet_under_rx_only_but_defers_on_serial_and_install(bus):
    assert bus.idle(300_001,0)==2  # idle RX does not block display standby
    assert bus.idle(350_000,8|128)==0  # serial + install activity
    assert bus.idle(360_000,8)==0
    assert bus.idle(370_000,0)==0
    assert bus.idle(400_000,0)==1
    assert bus.idle(670_000,0)==2
