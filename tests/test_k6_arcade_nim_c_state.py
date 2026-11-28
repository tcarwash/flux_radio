"""Cortex-M0-ready Nim game-state bytes must match the Python Radio Arcade v1.

Compile the same header for host calls and target M0; no radio/PTT/SDR access.
"""
from __future__ import annotations
import ctypes
from pathlib import Path
import shutil
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from k6_radio_arcade import ArcadeError, Frame, NimPeer, KIND_ACK, KIND_MOVE

C_WRAPPER=r'''
#include <stdint.h>
#include "k6_arcade_nim_state.h"
unsigned state_size(void){return sizeof(k6_an_t);}
int start(void *p,const uint8_t *a,const uint8_t *b,const uint8_t *s,uint32_t session){
    return k6_an_init((k6_an_t*)p,a,b,s,session);
}
int take(void *p,unsigned n,uint8_t *out){return k6_an_move((k6_an_t*)p,n,out);}
int accept(void *p,const uint8_t *in,unsigned n,uint8_t *out){
    return k6_an_receive((k6_an_t*)p,in,n,out);
}
uint32_t tag(void *p){return k6_an_tag((const k6_an_t*)p);}
unsigned stones(void *p){return ((k6_an_t*)p)->stones;}
unsigned turn(void *p){return ((k6_an_t*)p)->turn;}
unsigned next(void *p){return ((k6_an_t*)p)->next_who;}
unsigned winner(void *p){return ((k6_an_t*)p)->winner;}
unsigned pending(void *p){return ((k6_an_t*)p)->pending;}
void force_turn(void *p,unsigned turn){((k6_an_t*)p)->turn=(uint16_t)turn;}
'''


@pytest.fixture(scope='module')
def native(tmp_path_factory):
    compiler=shutil.which('cc')
    if not compiler:pytest.skip('Host C compiler unavailable')
    folder=tmp_path_factory.mktemp('nim_c')
    code=folder/'nim.c';code.write_text(C_WRAPPER)
    lib=folder/'nim.so'
    subprocess.run([compiler,'-shared','-fPIC','-O2','-Wall','-Wextra','-Werror',
                    '-I',str(ROOT/'c/k6/mod'),str(code),'-o',str(lib)],
                   check=True,capture_output=True,timeout=20)
    c=ctypes.CDLL(str(lib))
    c.state_size.restype=ctypes.c_uint
    for func,types in {
        'start':[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint32],
        'take':[ctypes.c_void_p,ctypes.c_uint,ctypes.c_void_p],
        'accept':[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint,ctypes.c_void_p],
        'tag':[ctypes.c_void_p],
        'stones':[ctypes.c_void_p],
        'turn':[ctypes.c_void_p],
        'next':[ctypes.c_void_p],
        'winner':[ctypes.c_void_p],
        'pending':[ctypes.c_void_p],
        'force_turn':[ctypes.c_void_p,ctypes.c_uint],
    }.items():
        getattr(c,func).argtypes=types
        getattr(c,func).restype=None if func=='force_turn' else ctypes.c_uint32 if func=='tag' else ctypes.c_int
    return c


def ident(s):
    return ctypes.create_string_buffer(s.encode('ascii').ljust(8,b'\0'),8)


class CPeer:
    def __init__(self,lib,local,remote,starter,session=0x12345678):
        self.lib=lib
        self.p=ctypes.create_string_buffer(lib.state_size())
        self.local=local;self.remote=remote;self.starter=starter
        assert lib.start(self.p,ident(local),ident(remote),ident(starter),session)==0

    def move(self,take):
        b=ctypes.create_string_buffer(35)
        rc=self.lib.take(self.p,take,b)
        return rc,bytes(b)

    def receive(self,data):
        buf=ctypes.create_string_buffer(data,len(data))
        out=ctypes.create_string_buffer(35)
        rc=self.lib.accept(self.p,buf,len(data),out)
        return rc,bytes(out)

    def snapshot(self):
        l=self.lib
        return (l.stones(self.p),l.turn(self.p),l.next(self.p),
                l.winner(self.p),l.pending(self.p),l.tag(self.p))


def agree(c,py):
    snapshot=py.snapshot()
    next_who=0 if snapshot.next_station is None else 1 if snapshot.next_station==py.starter else 2
    winner=0 if snapshot.winner is None else 1 if snapshot.winner==py.starter else 2
    assert c.snapshot()==(snapshot.stones,snapshot.turn,next_who,winner,
                          int(snapshot.waiting_for_ack),py._tag())


@pytest.mark.parametrize('starter', ['AG7SU','K7ABC'])
@pytest.mark.parametrize('session',[1,0x12345678,0xFFFFFFFF])
def test_replay_five_turns_and_exact_crc32_tags(native,starter,session):
    ca=CPeer(native,'AG7SU','K7ABC',starter,session)
    cb=CPeer(native,'K7ABC','AG7SU',starter,session)
    pa=NimPeer('AG7SU','K7ABC',session,starter)
    pb=NimPeer('K7ABC','AG7SU',session,starter)
    agree(ca,pa);agree(cb,pb)
    for take in (3,2,3,2,2):
        a,b,ap,bp=(ca,cb,pa,pb) if pa.next_station=='AG7SU' else (cb,ca,pb,pa)
        wire=ap.move(take)
        rc,actual=a.move(take)
        assert rc==0 and actual==wire
        agree(a,ap)
        ack=bp.receive(wire)
        reply_rc,reply=b.receive(wire)
        assert reply_rc==1 and reply==ack
        assert Frame.decode(ack).kind==KIND_ACK
        agree(b,bp)
        # An exact repeated move is ACKed again without changing the state.
        before=b.snapshot()
        rc,repeat=b.receive(wire)
        assert rc==1 and repeat==ack and b.snapshot()==before
        assert bp.receive(wire)==ack
        assert a.receive(ack)[0]==0
        assert ap.receive(ack) is None
        agree(a,ap)
        assert a.receive(ack)[0]==0  # delayed/repeated ACK, state unchanged
        assert not a.snapshot()[4]
    assert ca.snapshot()[0]==cb.snapshot()[0]==0
    assert pa.snapshot().winner==pb.snapshot().winner


def test_corruption_wrong_session_wrong_destination_conflict_no_state_change(native):
    a=CPeer(native,'AG7SU','K7ABC','AG7SU')
    b=CPeer(native,'K7ABC','AG7SU','AG7SU')
    pa=NimPeer('AG7SU','K7ABC',0x12345678,'AG7SU')
    wire=pa.move(2)
    assert a.move(2)==(0,wire)
    bad=bytearray(wire);bad[32]^=0x04
    for frame in (bytes(bad),wire[:-1],wire+b'\0',
                  Frame(KIND_MOVE,7,1,'AG7SU','K7ABC',10,2).encode(),
                  Frame(KIND_MOVE,0x12345678,1,'AG7SU','K7DEF',10,2).encode(),
                  Frame(KIND_MOVE,0x12345678,1,'AG7SU','K7ABC',0,2).encode()):
        before=b.snapshot()
        assert b.receive(frame)[0]==-1
        assert b.snapshot()==before
    assert b.receive(wire)[0]==1
    conflict=Frame(KIND_MOVE,0x12345678,1,'AG7SU','K7ABC',0,1).encode()
    before=b.snapshot()
    assert b.receive(conflict)[0]==-1
    assert b.snapshot()==before


def test_lost_ack_implicitly_confirmed_by_next_remote_move(native):
    ca=CPeer(native,'AG7SU','K7ABC','AG7SU')
    cb=CPeer(native,'K7ABC','AG7SU','AG7SU')
    pa=NimPeer('AG7SU','K7ABC',0x12345678,'AG7SU')
    pb=NimPeer('K7ABC','AG7SU',0x12345678,'AG7SU')
    first=pa.move(2);assert ca.move(2)==(0,first)
    ack=pb.receive(first);assert cb.receive(first)==(1,ack)
    # Ignore first ACK, let the responder play its next turn.
    second=pb.move(3);assert cb.move(3)==(0,second)
    second_ack=pa.receive(second)
    assert ca.receive(second)==(1,second_ack)
    assert not pa.snapshot().waiting_for_ack
    assert not ca.snapshot()[4]
    assert pb.receive(second_ack) is None
    assert cb.receive(second_ack)[0]==0
    agree(ca,pa);agree(cb,pb)


def test_invalid_starter_callsign_and_session_rejected(native):
    state=ctypes.create_string_buffer(native.state_size())
    for starter,session in [('N0BAD',0),('N0BAD',1),('AG7SU',0)]:
        assert native.start(state,ident('AG7SU'),ident('K7ABC'),ident(starter),session)==-1
    assert native.start(state,ident('AG7SU'),ident('AG7SU'),ident('AG7SU'),1)==-1
    assert native.start(state,ident('BAD--'),ident('K7ABC'),ident('K7ABC'),1)==-1


def test_invalid_move_pending_or_wraparound_fail_closed(native):
    a=CPeer(native,'AG7SU','K7ABC','AG7SU')
    before=a.snapshot()
    for n in (0,4,99):
        assert a.move(n)[0]==-1 and a.snapshot()==before
    assert a.move(3)[0]==0
    before=a.snapshot()
    assert a.move(1)[0]==-1 and a.snapshot()==before
    a=CPeer(native,'AG7SU','K7ABC','AG7SU')
    native.force_turn(a.p,0xFFFF)
    assert a.move(1)[0]==-1


def test_cortex_m0_object_compiles_without_runtime_or_register_access(tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Target clang unavailable')
    source=tmp_path/'m0.c'
    source.write_text('''#include "k6_arcade_nim_state.h"\nint invoke(const uint8_t *a,const uint8_t *b,uint8_t *o) {
  k6_an_t s;
  if(k6_an_init(&s,a,b,a,42u))return -1;
  return k6_an_move(&s,3,o);
}\n''')
    out=tmp_path/'m0.o'
    subprocess.run([clang,'--target=thumbv6m-none-eabi','-mcpu=cortex-m0','-mthumb',
                    '-Oz','-fropi','-ffreestanding','-fno-builtin','-Wall','-Werror',
                    '-I',str(ROOT/'c/k6/mod'),'-c',str(source),'-o',str(out)],
                   check=True,capture_output=True,timeout=20)
    assert 0<out.stat().st_size<10000


def test_two_c_game_states_over_actual_compiled_m0_fsk_iq_link(native):
    """Both application endpoints are C; transport carries only decoded IQ."""
    import types
    if ('tools' not in sys.modules or str(ROOT/'tools') not in
            getattr(sys.modules['tools'],'__path__', [])):
        pkg=types.ModuleType('tools');pkg.__path__=[str(ROOT/'tools')]
        sys.modules['tools']=pkg
    sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
    from tools.k6_arcade_virtual_rf import VirtualFSKLink
    link=VirtualFSKLink(drops={(1,KIND_ACK,1)},corrupt={(2,KIND_MOVE,1)})
    ca=CPeer(native,'AG7SU','K7ABC','AG7SU')
    cb=CPeer(native,'K7ABC','AG7SU','AG7SU')
    pa=NimPeer('AG7SU','K7ABC',0x12345678,'AG7SU')
    pb=NimPeer('K7ABC','AG7SU',0x12345678,'AG7SU')
    for take in (3,2,3,2,2):
        actor,receiver,p_actor,p_receiver=(ca,cb,pa,pb) if pa.next_station=='AG7SU' else (cb,ca,pb,pa)
        expected=p_actor.move(take)
        assert actor.move(take)==(0,expected)
        for attempt in (1,2,3):
            data=link.send(expected,attempt=attempt)
            if data is not None:
                rr,reply=receiver.receive(data)
                assert rr==1
                assert reply==p_receiver.receive(data)
                ack=link.send(reply,attempt=attempt)
                if ack is not None:
                    assert actor.receive(ack)[0]==0
                    assert p_actor.receive(ack) is None
            if not actor.snapshot()[4]:break
        else:
            pytest.fail('C peer failed to receive a bounded ACK over virtual FSK')
        agree(ca,pa);agree(cb,pb)
    assert ca.snapshot()[0]==cb.snapshot()[0]==0
    assert ca.snapshot()[3]==cb.snapshot()[3]==1
    assert len(link.records)==13  # baseline 10 + 2 lost-ACK replay + 1 corrupted MOVE
    assert sum(r.reason=='invalid frame/CRC/pad' for r in link.records)==1
    assert sum(r.reason=='scheduled virtual receiver erasure' for r in link.records)==1
    assert all(r.tx_completed==1 and r.rx_overruns==0 for r in link.records)


def test_m0_in_place_rx_ack_buffer_sharing_does_not_break_replay(native):
    """A single 35-byte RX/ACK scratch buffer can be reused in compact RAM."""
    a=CPeer(native,'AG7SU','K7ABC','AG7SU')
    b=CPeer(native,'K7ABC','AG7SU','AG7SU')
    py=NimPeer('AG7SU','K7ABC',0x12345678,'AG7SU')
    packet=py.move(3)
    assert a.move(3)==(0,packet)
    # Python reference computes the ACK tag, not a guessed literal.
    py_b=NimPeer('K7ABC','AG7SU',0x12345678,'AG7SU')
    reply=py_b.receive(packet)
    shared=ctypes.create_string_buffer(packet,len(packet))
    assert native.accept(b.p,shared,len(packet),shared)==1
    assert bytes(shared)==reply
    assert a.receive(reply)[0]==0
    # A duplicate RX turn must reproduce the *same* ACK after in-place use.
    shared=ctypes.create_string_buffer(packet,len(packet))
    assert native.accept(b.p,shared,len(packet),shared)==1
    assert bytes(shared)==reply
    assert b.snapshot()[1]==1 and b.snapshot()[0]==9


def test_many_legal_random_games_and_duplicate_rx_parity(native):
    """Deterministic property check across variable endings, not only fixed moves."""
    import random
    rng=random.Random(20261128)
    for session in range(1,65):
        starter=('AG7SU' if session%2 else 'K7ABC')
        ca=CPeer(native,'AG7SU','K7ABC',starter,session)
        cb=CPeer(native,'K7ABC','AG7SU',starter,session)
        pa=NimPeer('AG7SU','K7ABC',session,starter)
        pb=NimPeer('K7ABC','AG7SU',session,starter)
        while not pa.winner:
            cfrom,cto,pfrom,pto=(ca,cb,pa,pb) if pa.next_station=='AG7SU' else (cb,ca,pb,pa)
            take=rng.randint(1,min(3,pfrom.stones))
            outgoing=pfrom.move(take)
            assert cfrom.move(take)==(0,outgoing)
            ack=pto.receive(outgoing)
            assert cto.receive(outgoing)==(1,ack)
            if session%3==0:
                assert cto.receive(outgoing)==(1,ack)
                assert pto.receive(outgoing)==ack
            assert cfrom.receive(ack)[0]==0
            assert pfrom.receive(ack) is None
            agree(ca,pa);agree(cb,pb)
        assert ca.snapshot()[3]==cb.snapshot()[3]
        assert ca.snapshot()[1] <= 12
        assert not ca.snapshot()[4] and not cb.snapshot()[4]
