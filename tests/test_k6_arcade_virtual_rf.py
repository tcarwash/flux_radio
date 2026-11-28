"""Arcade packet exchange through compiled Cortex-M0 finite-FSK and sampled IQ.

Virtual channel only: no K6, no SDR hardware, and no permission to key PTT.
The tests never give outgoing frame bytes to a peer except via IQ demodulation.
"""
import sys
from pathlib import Path
import types
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
# The Python environment also contains an unrelated installed `tools` package.
# Resolve this repository's tools for an isolated test module, not a data path.
if ('tools' not in sys.modules or str(ROOT/'tools') not in
        getattr(sys.modules['tools'],'__path__', [])):
    package=types.ModuleType('tools')
    package.__path__=[str(ROOT/'tools')]
    sys.modules['tools']=package

from sim.k6emu.rf.virtual_link import Channel
from tools.k6_radio_arcade import ArcadeError, Frame, NimPeer, KIND_MOVE, KIND_ACK
from tools.k6_arcade_virtual_rf import VirtualFSKLink, play_game, AIR_FRAME_SIZE


def wire():
    return NimPeer('AG7SU','K7ABC',0x12345,'AG7SU').move(3)


def test_one_35_byte_frame_through_cortex_m0_fsk_tx_iq_and_independent_rx():
    link=VirtualFSKLink()
    outbound=wire()
    assert AIR_FRAME_SIZE==36
    incoming=link.send(outbound)
    assert incoming==outbound  # not a copy from TX; independently decoded
    assert Frame.decode(incoming).sender=='AG7SU'
    assert link.records[0].rx_frames==1
    assert link.records[0].tx_completed==1
    assert link.records[0].rx_crc_valid==1
    assert link.records[0].tx_stack_bytes<512
    assert link.records[0].rx_stack_bytes<512
    assert link.records[0].rx_overruns==link.records[0].rx_underflows==0
    assert link.airtime_ms>0


def test_full_five_turn_game_over_actual_virtual_waveform_and_ack():
    r=play_game()
    assert (r['winner'],r['turns'],r['stones'])==('AG7SU',5,0)
    assert r['attempted']==r['delivered']==10
    assert r['clean']
    assert [x['kind'] for x in r['records']]==['MOVE','ACK']*5
    assert all(x['reason']=='ok' and x['rx_frames']==1 and x['rx_crc_valid']==1 and
               x['rx_overruns']==x['rx_underflows']==0 and x['tx_completed']==1
               for x in r['records'])
    assert r['airtime_ms']>1500
    assert r['mode'].endswith('NO REAL RF')


def test_ack_erasure_recovers_by_repeating_identical_pending_data():
    r=play_game(drops={(1,KIND_ACK,1)})
    assert (r['winner'],r['turns'])==('AG7SU',5)
    assert r['attempted']==12
    assert sum(x['reason']=='scheduled virtual receiver erasure' for x in r['records'])==1
    assert [(x['kind'],x['turn'],x['attempt']) for x in r['records'][:4]] == [
        ('MOVE',1,1),('ACK',1,1),('MOVE',1,2),('ACK',1,2)]
    assert sum(x['delivered'] for x in r['records'])==11


def test_one_burst_corrupted_before_iq_crc_and_retry():
    r=play_game(corrupt={(1,KIND_MOVE,1)})
    assert (r['winner'],r['turns'])==('AG7SU',5)
    assert r['attempted']==11
    bad=r['records'][0]
    assert bad['kind']=='MOVE' and bad['rx_frames']==1
    assert bad['rx_crc_valid']==0 and not bad['delivered']
    assert bad['reason']=='invalid frame/CRC/pad'
    assert r['records'][1]['turn']==1 and r['records'][1]['attempt']==2
    assert r['records'][1]['delivered']


def test_move_erasure_then_lost_ack_retries_but_applies_once():
    r=play_game(drops={(1,KIND_MOVE,1),(2,KIND_ACK,1)},
                corrupt={(3,KIND_MOVE,1)},max_attempts=3)
    assert r['winner']=='AG7SU' and r['turns']==5
    assert r['attempted']==14  # baseline 10 +1 missing MOVE +2 lost ACK +1 CRC
    bad=[x for x in r['records'] if not x['delivered']]
    assert len(bad)==3
    assert {x['reason'] for x in bad} == {
        'scheduled virtual receiver erasure','invalid frame/CRC/pad'}


def test_bounded_refusal_when_link_never_delivers():
    with pytest.raises(ArcadeError,match='timeout at turn 1 after 2 attempts'):
        play_game(drops={(1,KIND_MOVE,1),(1,KIND_MOVE,2)},max_attempts=2)
    with pytest.raises(ArcadeError,match='timeout at turn 1 after 1 attempts'):
        play_game(drops={(1,KIND_ACK,1)},max_attempts=1)
    with pytest.raises(ValueError):
        play_game(max_attempts=0)
    with pytest.raises(ValueError):
        play_game(moves=(3,3,3,3,3))  # invalid game move sequence is rejected after exhaustion


def test_wrong_frequency_or_large_clock_drift_does_not_invent_packets():
    for link in (VirtualFSKLink(rx_hz=433800000),
                 VirtualFSKLink(Channel(clock_ppm=15000))):
        data=link.send(wire())
        assert data is None
        assert link.records[0].tx_completed==1
        assert not link.records[0].delivered


def test_untrusted_wire_refused_before_virtual_transmitter():
    link=VirtualFSKLink()
    with pytest.raises(ArcadeError):link.send(wire()+b'\x00')
    broken=bytearray(wire());broken[32]^=0x40
    with pytest.raises(ArcadeError,match='CRC'):link.send(bytes(broken))
    assert not link.records
    with pytest.raises(ValueError):VirtualFSKLink(drops={(1,KIND_MOVE,0)})
    with pytest.raises(ValueError):VirtualFSKLink(corrupt={(1,KIND_ACK,1,99)})
    with pytest.raises(ValueError):VirtualFSKLink(rate=12_000)


def test_virtual_provider_never_exposes_hardware_commands():
    # Deliberate separation from K6 mailbox, native register writer, PTT and
    # loaded modem discovery. The simulation uses compiled *fixture* calls.
    link=VirtualFSKLink()
    assert not hasattr(link,'key_ptt') and not hasattr(link,'serial_write')
    assert not hasattr(link,'stage_packet') and not hasattr(link,'radio_port')
