"""No RF: canonical game frames, replay, CRC, native-C interoperability and turn replay."""
from __future__ import annotations
import ctypes
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import k6_radio_arcade as arc


def peers(session=0x1234):
    return arc.NimPeer('AG7SU','K7ABC',session,'AG7SU'),arc.NimPeer('K7ABC','AG7SU',session,'AG7SU')


def test_frame_roundtrip_is_fixed_bounded_and_crc_checked():
    a,b=peers()
    raw=a.move(3)
    f=arc.Frame.decode(raw)
    assert len(raw)==arc.FRAME_SIZE==35
    assert f.kind==arc.KIND_MOVE and f.turn==1 and f.action==3
    assert f.session==0x1234 and f.sender=='AG7SU' and f.receiver=='K7ABC'
    assert f.encode()==raw
    corrupted=bytearray(raw)
    corrupted[32]^=1
    with pytest.raises(arc.ArcadeError,match='CRC'):
        arc.Frame.decode(bytes(corrupted))
    with pytest.raises(arc.ArcadeError,match='length'):
        arc.Frame.decode(raw+b'\0')
    with pytest.raises(arc.ArcadeError,match='length'):
        arc.Frame.decode(raw[:-1])
    for idx in (0,2,3,4,5):
        broken=bytearray(raw)
        broken[idx]=0xFE
        import binascii,struct
        struct.pack_into('<H',broken,33,binascii.crc_hqx(broken[:33],0xFFFF))
        with pytest.raises(arc.ArcadeError):arc.Frame.decode(bytes(broken))


def test_bad_call_padding_reserved_flags_and_noncanonical_rejected():
    f=arc.Frame(arc.KIND_MOVE,1,1,'AG7SU','K7ABC',1,1)
    with pytest.raises(arc.ArcadeError):arc.Frame(1,1,1,'AG7SU','AG7SU',1,1).encode()
    for call in ('ag7su','A2','ZZZZ','AG7/US','AG7SU\x00X'):
        with pytest.raises(arc.ArcadeError):arc.Frame(1,1,1,call,'K7ABC',1,1).encode()
    with pytest.raises(arc.ArcadeError):arc.Frame(1,1,0,'AG7SU','K7ABC',1,1).encode()
    with pytest.raises(arc.ArcadeError):arc.Frame(1,0,1,'AG7SU','K7ABC',1,1).encode()
    with pytest.raises(arc.ArcadeError):arc.Frame(1,1,1,'AG7SU','K7ABC',1,0).encode()
    raw=bytearray(f.encode())
    raw[12:20]=b'AG7\x00SUX\x00'
    import binascii,struct
    struct.pack_into('<H',raw,33,binascii.crc_hqx(raw[:33],0xFFFF))
    with pytest.raises(arc.ArcadeError,match='padding'):arc.Frame.decode(bytes(raw))


def test_complete_game_over_virtual_packet_channel_with_loss_replay_and_ack():
    a,b=peers()
    # Deliberately drop the first ACK; replay of an identical DATA message
    # must not mutate peer state, but must regenerate the same ACK.
    first=a.move(3)
    ack=b.receive(first)
    assert b.receive(first)==ack
    assert b.snapshot().stones==9 and b.snapshot().turn==1
    assert a.pending()==first
    with pytest.raises(arc.ArcadeError):a.move(2)
    assert a.receive(ack) is None
    assert not a.snapshot().waiting_for_ack
    assert a.receive(ack) is None  # ACK duplicate
    game=[(b,a,2),(a,b,3),(b,a,2),(a,b,2)]
    for sender,receiver,take in game:
        frame=sender.move(take)
        reply=receiver.receive(frame)
        assert arc.Frame.decode(reply).kind==arc.KIND_ACK
        assert receiver.receive(frame)==reply
        sender.receive(reply)
        assert a.snapshot()==b.snapshot()
    assert a.snapshot().winner=='AG7SU'
    assert a.snapshot().stones==0
    with pytest.raises(arc.ArcadeError,match='turn'):
        a.move(1)
    # A stale move from a different peer session can never change the winner.
    with pytest.raises(arc.ArcadeError):
        b.receive(first)
    assert a.snapshot().winner == b.snapshot().winner == 'AG7SU'


def test_cross_session_spoofed_direction_illegal_turn_and_bad_tag_rejected():
    a,b=peers()
    first=a.move(2)
    wrong=arc.NimPeer('K7ABC','AG7SU',999,'AG7SU')
    with pytest.raises(arc.ArcadeError,match='Wrong session'):
        wrong.receive(first)
    with pytest.raises(arc.ArcadeError,match='Wrong session'):
        a.receive(first)  # loopback is not a remote packet
    bad=arc.Frame(arc.KIND_MOVE,0x1234,1,'AG7SU','K7ABC',123,2).encode()
    with pytest.raises(arc.ArcadeError,match='Stale'):
        b.receive(bad)
    ack=b.receive(first)
    a.receive(ack)
    with pytest.raises(arc.ArcadeError,match='Stale'):
        b.receive(arc.Frame(arc.KIND_MOVE,0x1234,1,'AG7SU','K7ABC',777,1).encode())
    assert b.snapshot().turn==1 and b.snapshot().stones==10


def test_modem_selection_requires_real_bidirectional_packet_capabilities():
    providers=[{'name':'sotto','family':'voice','rx_packets':True,'tx_packets':True,'verified':True,'ready':True,'max_payload':70},
               {'name':'KISS TX','family':'kiss_packet','rx_packets':False,'tx_packets':True,'verified':True,'ready':True,'max_payload':255},
               {'name':'unverified','family':'native_fsk','rx_packets':True,'tx_packets':True,'verified':False,'ready':True,'max_payload':64}]
    with pytest.raises(arc.ArcadeError,match='No verified'):
        arc.choose_packet_provider(providers)
    qualified={'name':'test-virtual','family':'native_fsk','rx_packets':True,'tx_packets':True,
               'verified':True,'ready':True,'max_payload':35}
    assert arc.choose_packet_provider([*providers,qualified])['name']=='test-virtual'
    with pytest.raises(arc.ArcadeError):arc.choose_packet_provider([*providers,qualified],preferred='KISS TX')
    with pytest.raises(arc.ArcadeError):arc.choose_packet_provider([{**qualified,'max_payload':34}])
    with pytest.raises(arc.ArcadeError):arc.choose_packet_provider([{**qualified,'verified':'yes'}])


def test_implicit_ack_if_return_packet_arrives_before_ack():
    a,b=peers()
    first=a.move(2)
    b.receive(first)  # ACK lost
    reply=b.move(3)
    a_ack=a.receive(reply)
    assert a.snapshot().turn==2
    assert a.pending() is None  # opponent turn itself proves previous delivery
    assert a_ack is not None
    assert b.receive(a_ack) is None
    assert a.snapshot()==b.snapshot()


def test_virtual_link_deterministic_loss_reordering_and_illegal_packet_replay():
    # No RF simulation or hardware: exercise transport-neutral packet retry
    # with an ack that disappears for each turn. Delayed ACK never undoes state.
    for seed in range(25):
        a,b=peers(session=seed+1)
        take_sequence=(1,3,2,1,3,2)
        for take in take_sequence:
            actor=a if a.snapshot().next_station=='AG7SU' else b
            other=b if actor is a else a
            if actor.snapshot().winner:break
            take=min(take,actor.snapshot().stones)
            wire=actor.move(take)
            ack=other.receive(wire)
            if seed%3 == 0:  # lost first ACK
                assert other.receive(actor.pending())==ack
            actor.receive(ack)
            if seed%2:actor.receive(ack)
            assert a.snapshot()==b.snapshot()
            if a.snapshot().winner:break
        assert a.snapshot().turn > 0
        assert not a.snapshot().waiting_for_ack
        assert not b.snapshot().waiting_for_ack


def test_provider_with_missing_name_or_unverified_mode_cannot_be_selected():
    good={'name':'virtual-fsk','family':'native_fsk','rx_packets':True,'tx_packets':True,
          'verified':True,'ready':True,'max_payload':64}
    for bad in ({**good,'name':None},{**good,'name':''},{**good,'name':1},
                {**good,'max_payload':True},{**good,'ready':1},{**good,'rx_packets':'yes'}):
        with pytest.raises(arc.ArcadeError):arc.choose_packet_provider([bad])


def test_native_c_header_agrees_with_python_vectors(tmp_path):
    compiler=shutil.which('cc')
    if not compiler:pytest.skip('Host C compiler not installed')
    harness=tmp_path/'arcade_wire.c'
    harness.write_text('''#include <stdint.h>\n#include "k6_arcade_wire.h"\nint k6_parse(const uint8_t *p,unsigned n) {k6_arc_frame_t f;return k6_arc_decode(&f,p,n);}\nint k6_copy(const uint8_t *p,unsigned n,uint8_t *out) {k6_arc_frame_t f; if(k6_arc_decode(&f,p,n))return -1;return k6_arc_encode(out,&f);}\n''')
    lib=tmp_path/'arcade_wire.so'
    subprocess.run([compiler,'-shared','-fPIC','-O2','-Wall','-Werror','-I',str(ROOT/'c/k6/mod'),
                    str(harness),'-o',str(lib)],check=True,capture_output=True,timeout=20)
    shared=ctypes.CDLL(str(lib))
    shared.k6_parse.argtypes=[ctypes.POINTER(ctypes.c_ubyte),ctypes.c_uint]
    shared.k6_parse.restype=ctypes.c_int
    shared.k6_copy.argtypes=[ctypes.POINTER(ctypes.c_ubyte),ctypes.c_uint,ctypes.POINTER(ctypes.c_ubyte)]
    shared.k6_copy.restype=ctypes.c_int
    for kind in (arc.KIND_MOVE,arc.KIND_ACK):
        for action in (1,2,3):
            data=arc.Frame(kind,0xFFFFFFFF,65535,'AG7SU','K7ABC',0xDEADBEEF,action).encode()
            arr=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
            copy=(ctypes.c_ubyte*len(data))()
            assert shared.k6_parse(arr,len(data))==0
            assert shared.k6_copy(arr,len(data),copy)==0
            assert bytes(copy)==data
            damaged=(ctypes.c_ubyte*len(data)).from_buffer_copy(data[:-1]+b'\xff')
            assert shared.k6_parse(damaged,len(data))!=0
    a=arc.Frame(arc.KIND_MOVE,1,1,'AG7SU','K7ABC',42,1).encode()
    obj=(ctypes.c_ubyte*len(a)).from_buffer_copy(a)
    assert shared.k6_parse(obj,len(a)-1)!=0
